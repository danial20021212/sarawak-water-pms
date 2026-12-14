import type { Placement } from '../lib/useWorkspace'
import type { ReviewRunEntry } from '../lib/useReviewRuns'
import { draftStatusInfo } from '../lib/gatewayText'

interface Props {
  /** The selected import's project version; the button shows only for version 2 or higher. */
  placement: Placement | null
  /** The latest run for this project version, if any. */
  entry: ReviewRunEntry | undefined
  onStart: () => void
  onOpenDraft: (draftId: number) => void
  onCheckAgain: (runId: number) => void
}

const button = 'rounded px-3 py-1.5 text-sm font-medium whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-60'
const link = 'text-sm font-medium whitespace-nowrap text-blue-700 hover:underline'

/** "Draft AI review" on the Schedule page: starts a review run and reports its progress plainly. */
export default function AiReviewButton({ placement, entry, onStart, onOpenDraft, onCheckAgain }: Props) {
  if (!placement || placement.version.number < 2) return null
  const s = entry?.state
  const working = s?.phase === 'requesting' || s?.phase === 'running'
  const n = placement.version.number

  let status = null
  if (s?.phase === 'requesting') status = <span className="text-slate-600">Starting the AI review…</span>
  else if (s?.phase === 'running') {
    status = <span className="text-slate-600">AI review running (run {s.runId}). This can take a minute.</span>
  } else if (s?.phase === 'done') {
    status =
      s.draftId != null ? (
        <>
          <span className="text-slate-700">
            Draft {s.draftId} is ready{s.draftStatus ? ` (${draftStatusInfo(s.draftStatus).label.toLowerCase()})` : ''}.
          </span>
          <button type="button" className={link} onClick={() => onOpenDraft(s.draftId as number)} data-testid="ai-review-open">
            Open draft
          </button>
        </>
      ) : (
        <span className="text-slate-700">Run {s.runId} finished without a draft.</span>
      )
  } else if (s?.phase === 'failed') {
    status = (
      <span className="text-red-700">
        AI review failed (run {s.runId}): {s.error}
      </span>
    )
  } else if (s?.phase === 'error') {
    status = (
      <>
        <span className="text-red-700">{s.message}</span>
        {s.runId != null && (
          <button type="button" className={link} onClick={() => onCheckAgain(s.runId as number)}>
            Check again
          </button>
        )}
      </>
    )
  }

  return (
    <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-x-3 gap-y-1 py-2 text-sm" data-testid="ai-review">
      {status && (
        <span className="flex min-w-0 flex-wrap items-center gap-x-2" data-testid="ai-review-status" data-phase={s?.phase}>
          {status}
        </span>
      )}
      <button
        type="button"
        onClick={onStart}
        disabled={working}
        className={`${button} bg-violet-700 text-white hover:bg-violet-800`}
        title={`Ask the AI gateway for a draft comment letter on version ${n}${
          placement.previous ? ` compared with version ${placement.previous.number}` : ''
        }. A named officer must approve it.`}
        data-testid="ai-review-button"
      >
        {working ? 'AI review running…' : 'Draft AI review'}
      </button>
    </div>
  )
}
