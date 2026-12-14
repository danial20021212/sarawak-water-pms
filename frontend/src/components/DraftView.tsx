import { useState } from 'react'
import type { Project } from '../types/api'
import type { Draft, DraftStatement, GuardrailFailure } from '../types/gateway'
import { approveDraft, editDraft, rejectDraft } from '../api/gateway'
import { actionErrorText, formatTimestamp, lastReview, reviewerText, sectionLabel } from '../lib/gatewayText'
import { useSourceActivities } from '../lib/useSourceActivities'
import { text } from '../lib/format'
import { AiDraftLabel, DraftStatusPill, ReviewHistory, SourceChips, StatementMarks } from './DraftParts'
import PrintLetter from './PrintLetter'

interface Props {
  draft: Draft
  /** The demo user acting on the draft (X-User-Id). */
  userId: string
  /** Schedule backend projects, for activity names and row numbers in the sources. */
  projects: Project[]
  /** Called after a successful edit, approval or rejection, so the draft and list are reloaded. */
  onChanged: () => void
}

const button = 'rounded px-3 py-1.5 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50'
const plain = `${button} border border-slate-300 bg-white text-slate-800 hover:bg-slate-50`

/** Statements grouped by section, in the letter's order. */
function groups<T extends { section: string }>(items: T[]): { section: string; items: { item: T; index: number }[] }[] {
  const out: { section: string; items: { item: T; index: number }[] }[] = []
  items.forEach((item, index) => {
    const last = out.at(-1)
    if (last && last.section === item.section) last.items.push({ item, index })
    else out.push({ section: item.section, items: [{ item, index }] })
  })
  return out
}

/** One AI draft: label, status, statements with sources and guardrail marks, history and actions. */
export default function DraftView({ draft, userId, projects, onChanged }: Props) {
  const c = draft.content ?? {}
  const statements = c.statements ?? []
  const versions = [...new Set(statements.flatMap((s) => s.sources.map((src) => src.version)))]
  const lookup = useSourceActivities(projects, draft.project_id, versions)
  const projectName = c.project_name ?? projects.find((p) => p.id === draft.project_id)?.name ?? draft.project_id

  const [editing, setEditing] = useState<DraftStatement[] | null>(null)
  const [comment, setComment] = useState('')
  const [confirm, setConfirm] = useState<'approve' | 'reject' | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const gr = draft.guardrail_result
  const approval = lastReview(draft.reviews, 'approve')
  const rejection = lastReview(draft.reviews, 'reject')
  const canAct = draft.status === 'draft'
  const officerCheck = c.edited ? (c.officer_check ?? null) : null

  // Guardrail failures belong to the AI's original statements; shown on blocked drafts, which can't change.
  const failuresByIndex = new Map<number, GuardrailFailure[]>()
  if (draft.status === 'blocked') {
    for (const f of gr?.failures ?? []) failuresByIndex.set(f.statement, [...(failuresByIndex.get(f.statement) ?? []), f])
  }

  async function act(prefix: string, action: () => Promise<void>, after?: () => void) {
    setBusy(true)
    setError(null)
    try {
      await action()
      after?.()
      setConfirm(null)
      setComment('')
      onChanged()
    } catch (err) {
      setError(actionErrorText(prefix, err))
    } finally {
      setBusy(false)
    }
  }

  const trimmedComment = comment.trim()
  const shown = editing ?? statements

  return (
    <div className="space-y-4 p-4" data-testid="draft-view" data-draft={draft.id}>
      {/* header */}
      <header className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <AiDraftLabel />
          <DraftStatusPill status={draft.status} />
          <h1 className="text-lg font-semibold text-slate-900">
            Draft {draft.id}: {text(projectName)}
          </h1>
        </div>
        <p className="text-sm text-slate-700">
          {c.current_version != null
            ? `Comment letter on version ${c.current_version}${c.previous_version != null ? `, compared with version ${c.previous_version}` : ''}.`
            : `Version ${text(draft.version_no)}.`}
        </p>
        <p className="text-xs text-slate-500">
          Requested by {draft.requested_by} · {formatTimestamp(draft.created_at)} · run {draft.run_id}
          {draft.model ? ` · model ${draft.model}` : ''}
          {draft.updated_at !== draft.created_at ? ` · last changed ${formatTimestamp(draft.updated_at)}` : ''}
        </p>
      </header>

      {/* status */}
      {draft.status === 'blocked' && (
        <section className="rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900" data-testid="blocked-banner">
          <p className="font-semibold">Blocked by the number guardrail. This draft can never be approved.</p>
          {gr && gr.failures.length > 0 ? (
            <>
              <p className="mt-1">Values in the AI text that are not in the cited data:</p>
              <ul className="mt-1 list-disc pl-5" data-testid="guardrail-failures">
                {gr.failures.map((f, i) => (
                  <li key={i}>
                    Statement {f.statement + 1} ({sectionLabel(f.section)}): “{f.text}”, {f.reason ?? f.kind}
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="mt-1">The gateway did not return the guardrail's failures.</p>
          )}
        </section>
      )}
      {draft.status === 'draft' && (
        <p className="rounded border border-blue-200 bg-blue-50 px-3 py-2 text-sm text-blue-900">
          Waiting for approval by a named officer or manager. Check each statement against its sources before approving.
        </p>
      )}
      {draft.status === 'approved' && (
        <section className="flex flex-wrap items-start justify-between gap-3 rounded border border-green-300 bg-green-50 px-3 py-2 text-sm text-green-900" data-testid="approved-banner">
          <div>
            <p className="font-semibold" data-testid="approved-by">
              {approval
                ? `Approved by ${reviewerText(approval)} on ${formatTimestamp(approval.created_at)}.`
                : 'Approved. The gateway did not return who approved it.'}
            </p>
            {approval?.self_approved && (
              <p className="mt-0.5 text-amber-900">The approver also requested this AI review.</p>
            )}
            {approval?.comment && <p className="mt-0.5 whitespace-pre-wrap">“{approval.comment}”</p>}
          </div>
          <button type="button" className={plain} onClick={() => window.print()} data-testid="print-button">
            Print / save as PDF
          </button>
          <PrintLetter draft={draft} approval={approval} />
        </section>
      )}
      {draft.status === 'rejected' && (
        <section className="rounded border border-slate-300 bg-slate-100 px-3 py-2 text-sm text-slate-800" data-testid="rejected-banner">
          <p className="font-semibold">
            {rejection
              ? `Rejected by ${reviewerText(rejection)} on ${formatTimestamp(rejection.created_at)}.`
              : 'Rejected. The gateway did not return who rejected it.'}
          </p>
          {rejection?.comment && <p className="mt-0.5 whitespace-pre-wrap">“{rejection.comment}”</p>}
        </section>
      )}

      {gr && (
        <p className="text-xs text-slate-500" data-testid="guardrail-summary">
          Guardrail on the AI's text: {gr.statements_checked} statements checked, {gr.statements_failed} failed,{' '}
          {gr.statements_unverified} unverified (no sources). It checks that every number, date and activity ID is in
          the cited data, not that the sentence is right.
        </p>
      )}
      {officerCheck && (
        <p
          className={`rounded border px-3 py-2 text-sm ${
            officerCheck.statements_flagged > 0 ? 'border-amber-300 bg-amber-50 text-amber-900' : 'border-slate-200 bg-slate-50 text-slate-700'
          }`}
          data-testid="officer-check"
        >
          Edited by an officer. The guardrail checked the edited text again (it does not block):{' '}
          {officerCheck.statements_checked} statements checked, {officerCheck.statements_flagged} flagged,{' '}
          {officerCheck.statements_unverified} unverified.
        </p>
      )}

      {/* statements */}
      <section className="space-y-3" data-testid="statements">
        {shown.length === 0 && <p className="text-sm text-slate-500">This draft has no statements.</p>}
        {groups(shown).map((g, gi) => (
          <div key={gi}>
            <h2 className="mb-1 text-xs font-semibold tracking-wide text-slate-500 uppercase">{sectionLabel(g.section)}</h2>
            <ul className="space-y-2">
              {g.items.map(({ item: st, index }) => (
                <li
                  key={index}
                  className={`space-y-1.5 rounded border px-3 py-2 ${
                    st.guardrail === 'fail'
                      ? 'border-red-300 bg-red-50'
                      : st.guardrail === 'flagged'
                        ? 'border-amber-300 bg-amber-50'
                        : 'border-slate-200 bg-white'
                  }`}
                  data-testid="statement"
                  data-guardrail={st.guardrail ?? ''}
                >
                  {editing ? (
                    <div className="flex items-start gap-2">
                      <textarea
                        value={st.text}
                        onChange={(e) =>
                          setEditing((list) => list && list.map((s, i) => (i === index ? { ...s, text: e.target.value } : s)))
                        }
                        rows={3}
                        className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1 text-sm"
                        aria-label={`Statement ${index + 1}`}
                        data-testid="statement-edit"
                      />
                      <button
                        type="button"
                        className="text-xs text-red-700 hover:underline"
                        onClick={() => setEditing((list) => list && list.filter((_, i) => i !== index))}
                      >
                        Remove
                      </button>
                    </div>
                  ) : (
                    <p className="text-sm whitespace-pre-wrap text-slate-900" data-testid="statement-text">
                      {st.text}
                    </p>
                  )}
                  <div className="flex flex-wrap items-center gap-2">
                    <SourceChips statement={st} lookup={lookup} />
                    {!editing && <StatementMarks statement={st} />}
                  </div>
                  {!editing && (failuresByIndex.get(index) ?? []).length > 0 && (
                    <ul className="list-disc pl-5 text-xs text-red-800" data-testid="statement-failures">
                      {(failuresByIndex.get(index) ?? []).map((f, i) => (
                        <li key={i}>
                          “{f.text}”: {f.reason ?? f.kind}
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>

      {/* actions: only a draft waiting for review */}
      {canAct && (
        <section className="space-y-2 rounded border border-slate-200 bg-slate-50 px-3 py-3" data-testid="draft-actions">
          <h2 className="text-sm font-semibold text-slate-800">
            {editing ? 'Edit the statements' : 'Your decision'}{' '}
            <span className="font-normal text-slate-500">(signed in as {userId}, demo only)</span>
          </h2>
          <label className="block text-sm">
            <span className="text-slate-600">
              {editing ? 'Reason for the edit (optional)' : 'Comment (optional when approving, required when rejecting)'}
            </span>
            <textarea
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              rows={2}
              className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1 text-sm"
              data-testid="draft-comment"
            />
          </label>

          {editing ? (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busy || editing.length === 0 || editing.some((s) => !s.text.trim())}
                className={`${button} bg-blue-600 text-white hover:bg-blue-700`}
                onClick={() =>
                  act(
                    'Not saved',
                    () =>
                      editDraft(userId, draft.id, {
                        statements: editing.map((s) => ({ section: s.section, text: s.text, sources: s.sources })),
                        ...(trimmedComment ? { comment: trimmedComment } : {}),
                      }),
                    () => setEditing(null),
                  )
                }
                data-testid="save-edit"
              >
                Save changes
              </button>
              <button type="button" className={plain} disabled={busy} onClick={() => setEditing(null)}>
                Cancel
              </button>
              <span className="self-center text-xs text-slate-500">
                Sections and sources stay as the AI cited them; every statement needs text.
              </span>
            </div>
          ) : confirm ? (
            <div className="flex flex-wrap items-center gap-2 rounded border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900" data-testid="confirm-row">
              <span>
                {confirm === 'approve'
                  ? `Approve this letter as ${userId}? An approved draft can't be changed.`
                  : `Reject this draft as ${userId}? A rejected draft can't be changed.`}
                {confirm === 'approve' && officerCheck && officerCheck.statements_flagged > 0 && (
                  <strong className="block">
                    {officerCheck.statements_flagged} edited statement(s) have values the cited data does not support.
                  </strong>
                )}
              </span>
              <button
                type="button"
                disabled={busy}
                className={`${button} ${confirm === 'approve' ? 'bg-green-700 hover:bg-green-800' : 'bg-red-700 hover:bg-red-800'} text-white`}
                onClick={() =>
                  confirm === 'approve'
                    ? act('Not approved', () => approveDraft(userId, draft.id, trimmedComment || null))
                    : act('Not rejected', () => rejectDraft(userId, draft.id, trimmedComment))
                }
                data-testid="confirm-action"
              >
                {confirm === 'approve' ? 'Yes, approve' : 'Yes, reject'}
              </button>
              <button type="button" className={plain} disabled={busy} onClick={() => setConfirm(null)}>
                Cancel
              </button>
            </div>
          ) : (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className={`${button} bg-green-700 text-white hover:bg-green-800`}
                disabled={busy}
                onClick={() => setConfirm('approve')}
                data-testid="approve-button"
              >
                Approve
              </button>
              <button
                type="button"
                className={`${button} bg-red-700 text-white hover:bg-red-800`}
                disabled={busy || !trimmedComment}
                title={trimmedComment ? undefined : 'Write a comment to reject'}
                onClick={() => setConfirm('reject')}
                data-testid="reject-button"
              >
                Reject
              </button>
              <button
                type="button"
                className={plain}
                disabled={busy}
                onClick={() => {
                  setError(null)
                  setEditing(statements.map((s) => ({ ...s })))
                }}
                data-testid="edit-button"
              >
                Edit statements
              </button>
            </div>
          )}

          {error && (
            <p className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" data-testid="action-error">
              {error}
            </p>
          )}
        </section>
      )}

      <section>
        <h2 className="mb-1 text-sm font-semibold text-slate-800">History</h2>
        <ReviewHistory reviews={draft.reviews} />
      </section>
    </div>
  )
}
