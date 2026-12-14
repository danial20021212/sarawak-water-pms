// Approvals: AI drafts of the projects the signed-in demo user may see (GET /api/drafts), and the
// selected draft. Everything comes from the AI gateway; if it is down, only this page says so.
import { useEffect, useState } from 'react'
import type { Project } from '../types/api'
import type { Draft, DraftStatus, DraftSummary } from '../types/gateway'
import { getDraft, listDrafts } from '../api/gateway'
import { formatTimestamp, gatewayErrorText } from '../lib/gatewayText'
import { text } from '../lib/format'
import DraftView from '../components/DraftView'
import { DraftStatusPill } from '../components/DraftParts'

interface Props {
  userId: string
  /** Schedule backend projects, for project names. */
  projects: Project[]
  selectedId: number | null
  onSelect: (draftId: number | null) => void
}

const FILTERS: { value: DraftStatus | ''; label: string }[] = [
  { value: '', label: 'All' },
  { value: 'draft', label: 'Waiting for approval' },
  { value: 'blocked', label: 'Blocked by guardrail' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
]

function ErrorBox({ message, onRetry, testId }: { message: string; onRetry: () => void; testId: string }) {
  return (
    <div className="space-y-2 rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" data-testid={testId}>
      <p>{message}</p>
      <button
        type="button"
        onClick={onRetry}
        className="rounded border border-red-300 bg-white px-2.5 py-1 text-sm text-red-800 hover:bg-red-100"
      >
        Retry
      </button>
    </div>
  )
}

export default function ApprovalsPage({ userId, projects, selectedId, onSelect }: Props) {
  const [filter, setFilter] = useState<DraftStatus | ''>('')
  const [listAttempt, setListAttempt] = useState(0)
  const [draftAttempt, setDraftAttempt] = useState(0)

  // ---- the list
  const listKey = `${userId}|${filter}|${listAttempt}`
  const [list, setList] = useState<{ key: string; items?: DraftSummary[]; error?: string } | null>(null)
  useEffect(() => {
    const key = `${userId}|${filter}|${listAttempt}`
    const ctrl = new AbortController()
    listDrafts(userId, filter || null, ctrl.signal)
      .then((items) => setList({ key, items }))
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) setList({ key, error: gatewayErrorText(err) })
      })
    return () => ctrl.abort()
  }, [userId, filter, listAttempt])
  // The previous list stays on screen while a refresh loads (same user and filter only).
  const items = list?.key.startsWith(`${userId}|${filter}|`) ? list.items : undefined
  const listError = list?.key === listKey ? list.error : undefined

  // ---- the selected draft (kept on screen while it reloads after an action)
  const [draft, setDraft] = useState<{ id: number; user: string; draft?: Draft; error?: string } | null>(null)
  useEffect(() => {
    if (selectedId == null) return
    const ctrl = new AbortController()
    getDraft(userId, selectedId, ctrl.signal)
      .then((d) => setDraft({ id: selectedId, user: userId, draft: d }))
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) setDraft({ id: selectedId, user: userId, error: gatewayErrorText(err) })
      })
    return () => ctrl.abort()
  }, [userId, selectedId, draftAttempt])
  const current = draft && draft.id === selectedId && draft.user === userId ? draft : null

  const refresh = () => {
    setListAttempt((n) => n + 1)
    setDraftAttempt((n) => n + 1)
  }
  const projectName = (id: string | null) => (id ? (projects.find((p) => p.id === id)?.name ?? id) : null)

  return (
    <div className="flex h-full min-h-0">
      {/* list */}
      <section className="flex w-80 shrink-0 flex-col border-r border-slate-200 bg-slate-50 lg:w-96" data-testid="approvals-list">
        <div className="space-y-2 border-b border-slate-200 px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            <h1 className="text-base font-semibold text-slate-900">Approvals</h1>
            <button
              type="button"
              onClick={refresh}
              className="rounded border border-slate-300 bg-white px-2.5 py-1 text-sm text-slate-700 hover:bg-slate-100"
            >
              Refresh
            </button>
          </div>
          <p className="text-xs text-slate-500">
            AI drafts for the projects {userId} may see, newest first. A named officer or manager approves each one.
          </p>
          <label className="flex items-center gap-2 text-sm">
            <span className="text-slate-600">Show</span>
            <select
              value={filter}
              onChange={(e) => setFilter(e.target.value as DraftStatus | '')}
              className="rounded border border-slate-300 bg-white px-2 py-1 text-sm"
              data-testid="draft-filter"
            >
              {FILTERS.map((f) => (
                <option key={f.value} value={f.value}>
                  {f.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-2">
          {listError ? (
            <ErrorBox message={`Could not load the drafts: ${listError}`} onRetry={refresh} testId="drafts-error" />
          ) : !items ? (
            <p className="p-2 text-sm text-slate-500">Loading drafts…</p>
          ) : items.length === 0 ? (
            <p className="p-2 text-sm text-slate-500" data-testid="drafts-empty">
              No drafts{filter ? ' with this status' : ''}.
            </p>
          ) : (
            <ul className="space-y-1">
              {items.map((d) => (
                <li key={d.id}>
                  <button
                    type="button"
                    onClick={() => onSelect(d.id)}
                    aria-current={d.id === selectedId ? 'true' : undefined}
                    className={`w-full rounded border px-3 py-2 text-left ${
                      d.id === selectedId ? 'border-blue-500 bg-white ring-2 ring-blue-200' : 'border-slate-200 bg-white hover:border-blue-300'
                    }`}
                    data-testid="draft-row"
                    data-draft={d.id}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium text-slate-900">Draft {d.id}</span>
                      <DraftStatusPill status={d.status} />
                    </div>
                    <div className="mt-0.5 truncate text-sm text-slate-700" title={projectName(d.project_id) ?? undefined}>
                      {text(projectName(d.project_id))} · version {text(d.version_no)}
                    </div>
                    <div className="text-xs text-slate-500">
                      Requested by {d.requested_by} · {formatTimestamp(d.created_at)}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>

      {/* the selected draft */}
      <div className="min-w-0 flex-1 overflow-y-auto">
        {selectedId == null ? (
          <p className="p-6 text-sm text-slate-500">Select a draft to read it.</p>
        ) : current?.error ? (
          <div className="p-4">
            <ErrorBox message={`Could not load draft ${selectedId}: ${current.error}`} onRetry={refresh} testId="draft-error" />
          </div>
        ) : current?.draft ? (
          <DraftView key={current.draft.id} draft={current.draft} userId={userId} projects={projects} onChanged={refresh} />
        ) : (
          <p className="p-6 text-sm text-slate-500">Loading draft {selectedId}…</p>
        )}
      </div>
    </div>
  )
}
