import { useEffect, useRef, useState } from 'react'
import type { Project } from '../types/api'
import { MAX_TEXT, type ChatTurn } from '../lib/useChats'
import { sourceVersions } from '../lib/gatewayText'
import { useSourceActivities } from '../lib/useSourceActivities'
import { formatInstant } from '../lib/format'
import { AiLabel, AssistantAnswer } from './AssistantParts'

interface Props {
  projectId: string
  projectName: string | null
  version: number
  turns: ChatTurn[]
  /** Schedule backend projects, for activity names and row numbers in sources. */
  projects: Project[]
  onAsk: (message: string) => void
  onClose: () => void
}

/** The AI chat about the selected project version, at the right of the Schedule page. */
export default function ChatPanel({ projectId, projectName, version, turns, projects, onAsk, onClose }: Props) {
  const [text, setText] = useState('')
  const busy = turns.some((t) => t.status === 'loading')
  const versions = sourceVersions(turns.flatMap((t) => t.response?.sources ?? []))
  const lookup = useSourceActivities(projects, projectId, versions)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [turns.length, busy])

  const send = () => {
    const message = text.trim()
    if (!message || busy) return
    onAsk(message)
    setText('')
  }

  return (
    <aside className="flex h-full w-[380px] shrink-0 flex-col border-l border-slate-200 bg-white" data-testid="chat-panel">
      <header className="flex items-start justify-between gap-2 border-b border-slate-200 px-4 py-3">
        <div className="min-w-0">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <AiLabel /> Ask AI about version {version}
          </h2>
          <p className="truncate text-xs text-slate-500" title={projectName ?? undefined}>
            {projectName ?? projectId}. Answers come from this version&apos;s schedule data; check the sources.
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded px-2 py-1 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
          aria-label="Close AI chat"
        >
          ✕
        </button>
      </header>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-3" data-testid="chat-messages">
        {turns.length === 0 && (
          <p className="text-sm text-slate-500">Ask a question about this version, for example which activities finish later.</p>
        )}
        {turns.map((t, i) => (
          <div key={i} className="space-y-2" data-testid="chat-turn" data-status={t.status}>
            <div className="ml-8 rounded bg-blue-600 px-3 py-2 text-sm whitespace-pre-wrap text-white">
              {t.question}
              <div className="mt-0.5 text-right text-[11px] text-blue-100">{formatInstant(t.askedAt)}</div>
            </div>
            <div className="mr-4 space-y-1">
              <AiLabel />
              {t.status === 'loading' && (
                <p className="animate-pulse text-sm text-slate-500" data-testid="chat-loading">
                  Looking at the schedule data…
                </p>
              )}
              {t.status === 'error' && (
                <p className="rounded border border-red-200 bg-red-50 px-2 py-1.5 text-sm text-red-800" data-testid="chat-error">
                  {t.error}
                </p>
              )}
              {t.status === 'done' && t.response && <AssistantAnswer response={t.response} lookup={lookup} />}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>

      <form
        className="space-y-2 border-t border-slate-200 px-4 py-3"
        onSubmit={(e) => {
          e.preventDefault()
          send()
        }}
      >
        <textarea
          value={text}
          maxLength={MAX_TEXT}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              send()
            }
          }}
          rows={2}
          placeholder="Ask about this version (Enter to send)"
          className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm"
          data-testid="chat-input"
        />
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs text-slate-500">AI answers can be wrong. They change nothing.</span>
          <button
            type="submit"
            disabled={busy || !text.trim()}
            className="rounded bg-violet-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-violet-800 disabled:cursor-not-allowed disabled:opacity-50"
            data-testid="chat-send"
          >
            {busy ? 'Waiting…' : 'Send'}
          </button>
        </div>
      </form>
    </aside>
  )
}
