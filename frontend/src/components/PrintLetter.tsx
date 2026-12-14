import { createPortal } from 'react-dom'
import type { Draft, DraftReview } from '../types/gateway'
import { formatTimestamp, reviewerText } from '../lib/gatewayText'

/**
 * The approved letter as printed: only the statements, the project and versions, and who approved it.
 * Rendered into <body> and shown only when printing (index.css hides #root in print), so the browser's
 * "Print / save as PDF" gives the letter alone.
 */
export default function PrintLetter({ draft, approval }: { draft: Draft; approval: DraftReview | null }) {
  const c = draft.content ?? {}
  const statements = c.statements ?? []
  return createPortal(
    <article className="print-letter" data-testid="print-letter">
      <h1 className="text-lg font-semibold">{c.project_name ?? draft.project_id}</h1>
      {c.current_version != null && (
        <p className="mb-6 text-sm">
          Programme version {c.current_version}
          {c.previous_version != null ? ` compared with version ${c.previous_version}` : ''}
        </p>
      )}
      {statements.map((s, i) => (
        <p key={i} className="mb-3 whitespace-pre-wrap">
          {s.text}
        </p>
      ))}
      <p className="mt-8 border-t border-black pt-2 text-xs">
        {approval
          ? `Prepared with AI assistance and approved by ${reviewerText(approval)} on ${formatTimestamp(approval.created_at)}.`
          : 'Prepared with AI assistance and approved.'}
      </p>
    </article>,
    document.body,
  )
}
