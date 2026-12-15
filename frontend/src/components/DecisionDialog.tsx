import { useEffect, useRef, useState } from 'react'
import type { AssistantResponse } from '../types/gateway'
import { approveVersion, assistantChat, rejectVersion } from '../api/gateway'
import { actionErrorText } from '../lib/gatewayText'
import { AiLabel, AssistantAnswer } from './AssistantParts'

interface Props {
  mode: 'approve' | 'reject'
  userId: string
  /** "Project Manager", for the confirmation sentence. */
  userLabel: string
  projectId: string
  projectName: string | null
  version: number
  onClose: () => void
  /** After a successful approval or rejection. */
  onDone: () => void
}

const button = 'rounded px-3 py-1.5 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50'
/** The gateway's limit for a reason or comment (main.Comment, main.RequiredComment). */
const MAX_REASON = 2000

const plain = `${button} border border-slate-300 bg-white text-slate-800 hover:bg-slate-50`

/**
 * Confirms an approval (optional comment) or a rejection (reason required) of one project version.
 * In the reject box, "Help me write" asks the AI to turn rough words into a reason; the user decides
 * whether to use it, can edit it, and still has to click Reject.
 */
export default function DecisionDialog({ mode, userId, userLabel, projectId, projectName, version, onClose, onDone }: Props) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [help, setHelp] = useState<{ status: 'loading' | 'done' | 'error'; response?: AssistantResponse; error?: string } | null>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const reject = mode === 'reject'
  const name = projectName ?? 'this project'

  useEffect(() => {
    box.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [busy, onClose])

  async function submit() {
    setBusy(true)
    setError(null)
    try {
      if (reject) await rejectVersion(userId, projectId, version, text.trim())
      else await approveVersion(userId, projectId, version, text.trim() || null)
      onDone()
    } catch (err) {
      setError(actionErrorText(reject ? 'Not rejected' : 'Not approved', err))
      setBusy(false)
    }
  }

  async function helpMeWrite() {
    setHelp({ status: 'loading' })
    try {
      const response = await assistantChat(userId, {
        project_id: projectId,
        version,
        message: text.trim(),
        history: [],
        mode: 'write_reason',
      })
      setHelp({ status: 'done', response })
    } catch (err) {
      setHelp({ status: 'error', error: actionErrorText('No suggestion', err) })
    }
  }

  const suggestion = help?.status === 'done' && help.response && !help.response.blocked ? help.response.answer : null

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-6">
      <div
        className="w-full max-w-xl rounded-lg bg-white shadow-xl"
        role="dialog"
        aria-modal="true"
        aria-labelledby="decision-title"
        data-testid="decision-dialog"
        data-mode={mode}
      >
        <header className="border-b border-slate-200 px-5 py-4">
          <h2 id="decision-title" className="text-lg font-semibold text-slate-900">
            {reject ? `Reject version ${version}?` : `Approve version ${version}?`}
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            You are {reject ? 'rejecting' : 'approving'} version {version} of “{name}” as {userLabel} (demo sign-in).
          </p>
        </header>

        <div className="space-y-3 px-5 py-4">
          <label className="block text-sm">
            <span className="text-slate-700">{reject ? 'Reason (required)' : 'Comment (optional)'}</span>
            <textarea
              ref={box}
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={4}
              maxLength={MAX_REASON}
              placeholder={reject ? 'Why is this version rejected? Rough words are fine; "Help me write" can tidy them.' : ''}
              className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5 text-sm"
              data-testid="decision-text"
            />
          </label>

          {reject && (
            <div className="space-y-2">
              <button
                type="button"
                className={`${plain} inline-flex items-center gap-1.5`}
                disabled={busy || help?.status === 'loading' || !text.trim()}
                title={text.trim() ? undefined : 'Type a few rough words first'}
                onClick={helpMeWrite}
                data-testid="help-write"
              >
                <AiLabel /> {help?.status === 'loading' ? 'Writing a suggestion…' : 'Help me write'}
              </button>
              {help?.status === 'error' && (
                <p className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" data-testid="help-error">
                  {help.error}
                </p>
              )}
              {help?.status === 'done' && help.response && (
                <div className="space-y-2 rounded border border-violet-200 bg-violet-50 px-3 py-2" data-testid="help-suggestion">
                  <div className="flex items-center gap-2 text-xs text-slate-600">
                    <AiLabel /> Suggested reason. Check it before you use it.
                  </div>
                  <AssistantAnswer response={help.response} lookup={null} />
                  {suggestion && (
                    <button type="button" className={plain} onClick={() => setText(suggestion)} data-testid="help-use">
                      Use this
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          {error && (
            <p className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" data-testid="decision-error">
              {error}
            </p>
          )}
        </div>

        <footer className="flex justify-end gap-2 border-t border-slate-200 px-5 py-3">
          <button type="button" className={plain} onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className={`${button} text-white ${reject ? 'bg-red-700 hover:bg-red-800' : 'bg-green-700 hover:bg-green-800'}`}
            disabled={busy || (reject && !text.trim())}
            onClick={submit}
            data-testid="decision-confirm"
          >
            {busy ? 'Sending…' : reject ? `Reject version ${version}` : `Approve version ${version}`}
          </button>
        </footer>
      </div>
    </div>
  )
}
