// How an AI assistant answer is shown (chat and "Help me write"). Only the gateway's text is shown:
// the answer, its sources, and the notice; a blocked answer shows only the notice.
import type { AssistantResponse } from '../types/gateway'
import { assistantSourceLabel, type VersionActivities } from '../lib/gatewayText'

/** Marks text written by the AI. */
export function AiLabel() {
  return (
    <span
      className="inline-block rounded bg-violet-100 px-1.5 py-0.5 text-[11px] leading-none font-semibold text-violet-800 ring-1 ring-violet-300"
      data-testid="ai-label"
    >
      AI
    </span>
  )
}

export function AssistantAnswer({
  response,
  lookup,
}: {
  response: AssistantResponse
  lookup: Map<number, VersionActivities> | null
}) {
  const sources = response.sources ?? []
  if (response.blocked) {
    return (
      <p className="rounded border border-amber-300 bg-amber-50 px-2 py-1.5 text-sm text-amber-900" data-testid="answer-blocked">
        {response.notice ?? 'The gateway blocked this answer and gave no reason.'}
      </p>
    )
  }
  return (
    <div className="space-y-1.5" data-testid="answer">
      <p className="text-sm whitespace-pre-wrap text-slate-900" data-testid="answer-text">
        {response.answer ?? ''}
      </p>
      {sources.length > 0 && (
        <div className="flex flex-wrap items-center gap-1" data-testid="answer-sources">
          <span className="text-xs text-slate-500">Sources:</span>
          {sources.map((s, i) => {
            const label = assistantSourceLabel(s, lookup)
            return (
              <span key={i} className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-700" title={label.title} data-testid="answer-source">
                {label.text}
              </span>
            )
          })}
        </div>
      )}
      {response.notice && <p className="text-xs text-slate-500" data-testid="answer-notice">{response.notice}</p>}
    </div>
  )
}
