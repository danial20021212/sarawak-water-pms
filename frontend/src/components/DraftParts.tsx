// Small pieces of the AI draft screens. They only format what the AI gateway returns.
import type { DraftReview, DraftStatement } from '../types/gateway'
import {
  draftStatusInfo,
  flagText,
  formatTimestamp,
  reviewerText,
  sourceLabel,
  type VersionActivities,
} from '../lib/gatewayText'
import { humanize } from '../lib/format'

/** Marks text written by the AI. */
export function AiDraftLabel() {
  return (
    <span
      className="inline-block rounded bg-violet-100 px-1.5 py-0.5 text-xs font-semibold whitespace-nowrap text-violet-800 ring-1 ring-violet-300"
      data-testid="ai-draft-label"
    >
      AI draft
    </span>
  )
}

export function DraftStatusPill({ status }: { status: string }) {
  const s = draftStatusInfo(status)
  return (
    <span
      className={`inline-block rounded-full px-2 py-0.5 text-xs font-semibold whitespace-nowrap ring-1 ${s.pill}`}
      data-testid="draft-status"
      data-status={status}
    >
      {s.label}
    </span>
  )
}

const chip = 'rounded px-1.5 py-0.5 text-xs whitespace-nowrap'

/** The statement's sources (version and activity), or the gateway's "unverified" mark. */
export function SourceChips({
  statement,
  lookup,
}: {
  statement: DraftStatement
  lookup: Map<number, VersionActivities> | null
}) {
  return (
    <div className="flex flex-wrap items-center gap-1" data-testid="statement-sources">
      <span className="text-xs text-slate-500">Sources:</span>
      {statement.sources.length === 0 && <span className="text-xs text-slate-400">none</span>}
      {statement.sources.map((src, i) => {
        const label = sourceLabel(src, lookup)
        return (
          <span key={i} className={`${chip} bg-slate-100 text-slate-700 tabular-nums`} title={label.title} data-testid="source">
            {label.text}
          </span>
        )
      })}
      {statement.unverified === true && (
        <span className={`${chip} bg-amber-100 font-medium text-amber-900`} data-testid="unverified">
          Unverified: no sources cited
        </span>
      )}
    </div>
  )
}

/** The gateway's per-statement guardrail result and the flags on it. */
export function StatementMarks({ statement }: { statement: DraftStatement }) {
  const flags = statement.officer_flags ?? []
  return (
    <>
      {statement.guardrail === 'fail' && (
        <span className={`${chip} bg-red-100 font-medium text-red-800`} data-testid="guardrail-fail">
          Guardrail: failed
        </span>
      )}
      {statement.guardrail === 'flagged' && (
        <span className={`${chip} bg-amber-100 font-medium text-amber-900`} data-testid="guardrail-flagged">
          Flagged after edit
        </span>
      )}
      {statement.guardrail === 'pass' && (
        <span className={`${chip} text-green-700`} data-testid="guardrail-pass">
          Guardrail: passed
        </span>
      )}
      {flags.length > 0 && (
        <ul className="w-full list-disc rounded border border-amber-200 bg-amber-50 py-1 pr-2 pl-6 text-xs text-amber-900" data-testid="officer-flags">
          {flags.map((f, i) => (
            <li key={i}>{flagText(f)}</li>
          ))}
        </ul>
      )}
    </>
  )
}

const ACTIONS: Record<string, string> = { edit: 'Edited', approve: 'Approved', reject: 'Rejected' }

/** Who did what with the draft, oldest first. */
export function ReviewHistory({ reviews }: { reviews: DraftReview[] }) {
  if (reviews.length === 0) return <p className="text-sm text-slate-500">No one has edited, approved or rejected this draft yet.</p>
  return (
    <ul className="divide-y divide-slate-100 text-sm" data-testid="review-history">
      {reviews.map((r, i) => (
        <li key={i} className="py-1.5" data-testid="review-row">
          <span className="text-slate-500 tabular-nums">{formatTimestamp(r.created_at)}</span>
          {' · '}
          <span className="font-medium text-slate-900">{reviewerText(r)}</span>
          {' · '}
          {ACTIONS[r.action] ?? humanize(r.action)}
          {r.self_approved && (
            <span className={`${chip} ml-2 bg-amber-100 text-amber-900`} data-testid="self-approved">
              Approved by the person who requested it
            </span>
          )}
          {r.comment && <p className="mt-0.5 whitespace-pre-wrap text-slate-700">“{r.comment}”</p>}
        </li>
      ))}
    </ul>
  )
}
