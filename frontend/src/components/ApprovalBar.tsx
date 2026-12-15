import type { VersionApproval } from '../types/gateway'
import type { Placement } from '../lib/useWorkspace'
import { approvalStatusInfo, roleLabel } from '../lib/approvals'
import { formatInstant } from '../lib/format'

interface Props {
  /** The selected import's project version; null for a standalone import. */
  placement: Placement | null
  approval: { items?: Map<number, VersionApproval>; error?: string; loading: boolean; reload: () => void }
  onDecide: (mode: 'approve' | 'reject') => void
  /** Null when the chat is not offered (e.g. to the contractor). */
  chat: { open: boolean; onToggle: () => void } | null
}

const button = 'rounded px-3 py-1 text-sm font-medium whitespace-nowrap'

/**
 * The selected version's approval status (Submitted / Approved / Rejected) with who, when and the
 * reason, from the AI gateway; Approve and Reject when the gateway says this user may decide; and the
 * "Ask AI" button. Gateway problems stay in this bar: the schedule views keep working.
 */
export default function ApprovalBar({ placement, approval, onDecide, chat }: Props) {
  let content
  if (!placement) {
    content = <span className="text-slate-500">Standalone import: it has no approval status until it is added to a project.</span>
  } else if (approval.error) {
    content = (
      <>
        <span className="text-red-700" data-testid="approval-error">
          Approval status not available: {approval.error}
        </span>
        <button type="button" className="text-sm text-blue-700 hover:underline" onClick={approval.reload}>
          Retry
        </button>
      </>
    )
  } else if (!approval.items) {
    content = <span className="text-slate-500">Loading the approval status…</span>
  } else {
    const a = approval.items.get(placement.version.number)
    if (!a) {
      content = (
        <span className="text-slate-500" data-testid="approval-none">
          The gateway has no approval record for version {placement.version.number}.
        </span>
      )
    } else {
      const s = approvalStatusInfo(a.status)
      // The demo users are named after their roles ("Project Manager"): don't repeat the role then.
      const role = a.by_role ? roleLabel(a.by_role) : null
      const who = a.by_name ? (role && role !== a.by_name ? `${a.by_name} (${role})` : a.by_name) : null
      content = (
        <>
          <span className="text-slate-600">Version {a.version}</span>
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-semibold whitespace-nowrap ring-1 ${s.pill}`}
            data-testid="approval-status"
            data-status={a.status}
          >
            {s.label}
          </span>
          {(who || a.at) && (
            <span className="text-slate-700" data-testid="approval-who">
              {who ? `by ${who}` : ''}
              {who && a.at ? ' · ' : ''}
              {a.at ? formatInstant(a.at) : ''}
            </span>
          )}
          {a.reason && (
            <span className="line-clamp-2 max-w-2xl min-w-0 text-slate-700" title={a.reason} data-testid="approval-reason">
              {a.status === 'rejected' ? 'Reason' : 'Comment'}: “{a.reason}”
            </span>
          )}
          {a.can_decide && (
            <span className="flex gap-2">
              <button
                type="button"
                className={`${button} bg-green-700 text-white hover:bg-green-800`}
                onClick={() => onDecide('approve')}
                data-testid="approve-version"
              >
                Approve
              </button>
              <button
                type="button"
                className={`${button} bg-red-700 text-white hover:bg-red-800`}
                onClick={() => onDecide('reject')}
                data-testid="reject-version"
              >
                Reject
              </button>
            </span>
          )}
        </>
      )
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm" data-testid="approval-bar">
      {content}
      {chat && placement && (
        <button
          type="button"
          onClick={chat.onToggle}
          aria-pressed={chat.open}
          className={`${button} ml-auto border border-violet-300 ${
            chat.open ? 'bg-violet-700 text-white hover:bg-violet-800' : 'bg-white text-violet-800 hover:bg-violet-50'
          }`}
          data-testid="chat-toggle"
        >
          {chat.open ? 'Close AI chat' : 'Ask AI'}
        </button>
      )}
    </div>
  )
}
