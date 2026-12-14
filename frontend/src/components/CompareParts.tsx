import type { ReactNode } from 'react'
import type {
  ActivityRef,
  CalendarDiff,
  RelationshipDiff,
  RelationshipRef,
  UnmatchedActivity,
  WbsDiff,
} from '../types/api'
import { formatFieldChange, formatHours } from '../lib/changes'
import { DASH, formatDate, formatDateTime, formatLag, text } from '../lib/format'
import type { IdDisplay } from '../lib/displayId'

export function Card({
  title,
  value,
  detail,
  tone,
  testId,
}: {
  title: string
  value: ReactNode
  detail?: ReactNode
  tone?: 'red' | 'green' | 'amber'
  testId?: string
}) {
  const color =
    tone === 'red' ? 'text-red-700' : tone === 'green' ? 'text-green-700' : tone === 'amber' ? 'text-amber-700' : 'text-slate-900'
  return (
    <div className="min-w-[180px] flex-1 rounded border border-slate-200 bg-white px-3 py-2" data-testid={testId}>
      <div className="text-xs text-slate-500">{title}</div>
      <div className={`text-xl font-semibold tabular-nums ${color}`}>{value}</div>
      {detail && <div className="mt-0.5 text-xs text-slate-600">{detail}</div>}
    </div>
  )
}

export function SectionBlock({ title, children, testId }: { title: string; children: ReactNode; testId?: string }) {
  return (
    <section className="space-y-2" data-testid={testId}>
      <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
      {children}
    </section>
  )
}

/** The response's notes. Always shown: they say what was calculated and how things were matched. */
export function NotesBox({ notes }: { notes: string[] }) {
  return (
    <SectionBlock title="About these numbers" testId="notes">
      <ul className="list-disc space-y-1 rounded border border-slate-200 bg-slate-50 py-2 pr-3 pl-8 text-sm text-slate-700">
        {notes.length === 0 ? <li>No notes from the server.</li> : notes.map((n, i) => <li key={i}>{n}</li>)}
      </ul>
    </SectionBlock>
  )
}

export function WarningBox({ title, children, testId }: { title: string; children: ReactNode; testId?: string }) {
  return (
    <div className="rounded border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900" data-testid={testId}>
      <p className="font-medium">{title}</p>
      {children}
    </div>
  )
}

const tableCls = 'w-full text-sm'
const thCls = 'border-b border-slate-200 bg-slate-50 px-2 py-1.5 text-left text-xs font-medium text-slate-600'
const tdCls = 'border-b border-slate-100 px-2 py-1 align-top'

export function ActivityRefTable({ items, empty, ids }: { items: ActivityRef[]; empty: string; ids: IdDisplay }) {
  if (items.length === 0) return <p className="text-sm text-slate-500">{empty}</p>
  return (
    <div className="overflow-x-auto rounded border border-slate-200">
      <table className={tableCls}>
        <thead>
          <tr>
            <th className={thCls}>{ids.header}</th>
            <th className={thCls}>Name</th>
            <th className={thCls}>WBS</th>
            <th className={thCls}>Start</th>
            <th className={thCls}>Finish</th>
            <th className={thCls}>Original duration (h)</th>
            <th className={thCls}>Critical</th>
          </tr>
        </thead>
        <tbody>
          {items.map((a, i) => (
            <tr key={`${a.activity_id ?? ''}-${i}`}>
              <td className={`${tdCls} font-medium`}>{ids.row(a)}</td>
              <td className={tdCls}>{text(a.name)}</td>
              <td className={tdCls}>{text(a.wbs_code)}</td>
              <td className={`${tdCls} tabular-nums`}>{formatDateTime(a.start)}</td>
              <td className={`${tdCls} tabular-nums`}>{formatDateTime(a.finish)}</td>
              <td className={`${tdCls} tabular-nums`}>{formatHours(a.original_duration_hours)}</td>
              <td className={tdCls}>{a.critical == null ? DASH : a.critical ? 'Yes' : 'No'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function UnmatchedWarning({ items, ids }: { items: UnmatchedActivity[]; ids: IdDisplay }) {
  if (items.length === 0) return null
  return (
    <WarningBox title={`${items.length} activit${items.length === 1 ? 'y was' : 'ies were'} not compared`} testId="unmatched">
      <ul className="mt-1 list-disc pl-5">
        {items.map((u, i) => (
          <li key={i}>
            <span className="font-medium">{ids.row(u)}</span> {text(u.name)} ({u.side === 'from' ? 'earlier side' : 'later side'}): {u.reason}
          </li>
        ))}
      </ul>
    </WarningBox>
  )
}

const relLabel = (ids: IdDisplay, r: { predecessor_activity_id?: string | null; successor_activity_id?: string | null }) =>
  `${ids.code(r.predecessor_activity_id)} → ${ids.code(r.successor_activity_id)}`

const relTypeLag = (r: RelationshipRef) => `${r.type}, lag ${formatLag(r.lag, r.lag_unit, r.lag_hours, null)}`

export function RelationshipSection({ diff, ids }: { diff: RelationshipDiff; ids: IdDisplay }) {
  const added = diff.added ?? []
  const removed = diff.removed ?? []
  const modified = diff.modified ?? []
  const ambiguous = diff.ambiguous ?? []
  if (!added.length && !removed.length && !modified.length && !ambiguous.length) {
    return <p className="text-sm text-slate-500">No relationship changes.</p>
  }
  return (
    <div className="space-y-3 text-sm">
      {ambiguous.length > 0 && (
        <WarningBox title={`${ambiguous.length} relationship pair(s) could not be compared`} testId="rel-ambiguous">
          <ul className="mt-1 list-disc pl-5">
            {ambiguous.map((a, i) => (
              <li key={i}>
                <span className="font-medium">{relLabel(ids, a)}</span>: {a.reason} (before: {a.from.map(relTypeLag).join('; ') || DASH}; after:{' '}
                {a.to.map(relTypeLag).join('; ') || DASH})
              </li>
            ))}
          </ul>
        </WarningBox>
      )}
      {modified.length > 0 && (
        <div>
          <h3 className="mb-1 font-medium text-slate-700">Modified ({modified.length})</h3>
          <table className={tableCls}>
            <thead>
              <tr>
                <th className={thCls}>Relationship</th>
                <th className={thCls}>Type (from → to)</th>
                <th className={thCls}>Lag (from → to)</th>
                <th className={thCls}>Lag difference</th>
              </tr>
            </thead>
            <tbody>
              {modified.map((m, i) => (
                <tr key={i}>
                  <td className={`${tdCls} font-medium`}>{relLabel(ids, m)}</td>
                  <td className={tdCls}>
                    {m.from.type} → {m.to.type}
                    {m.type_changed ? '' : ' (unchanged)'}
                  </td>
                  <td className={tdCls}>
                    {formatLag(m.from.lag, m.from.lag_unit, m.from.lag_hours, null)} →{' '}
                    {formatLag(m.to.lag, m.to.lag_unit, m.to.lag_hours, null)}
                  </td>
                  <td className={tdCls}>{m.lag_difference_hours == null ? DASH : `${m.lag_difference_hours} h`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {added.length > 0 && (
        <div>
          <h3 className="mb-1 font-medium text-slate-700">Added ({added.length})</h3>
          <ul className="list-disc pl-5">
            {added.map((r, i) => (
              <li key={i}>
                {relLabel(ids, r)} ({relTypeLag(r)})
              </li>
            ))}
          </ul>
        </div>
      )}
      {removed.length > 0 && (
        <div>
          <h3 className="mb-1 font-medium text-slate-700">Removed ({removed.length})</h3>
          <ul className="list-disc pl-5">
            {removed.map((r, i) => (
              <li key={i}>
                {relLabel(ids, r)} ({relTypeLag(r)})
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

export function CalendarSection({ diff }: { diff: CalendarDiff }) {
  const added = diff.added ?? []
  const removed = diff.removed ?? []
  const changed = diff.changed ?? []
  const ambiguous = diff.ambiguous ?? []
  if (!added.length && !removed.length && !changed.length && !ambiguous.length) {
    return <p className="text-sm text-slate-500">No calendar changes.</p>
  }
  const hpd = (v: number | null | undefined) => (v == null ? DASH : `${v} h/day`)
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm">
      {added.map((c, i) => (
        <li key={`a${i}`}>Added: {text(c.name)} ({hpd(c.hours_per_day)})</li>
      ))}
      {removed.map((c, i) => (
        <li key={`r${i}`}>Removed: {text(c.name)} ({hpd(c.hours_per_day)})</li>
      ))}
      {changed.map((c, i) => {
        const parts: string[] = []
        if (c.hours_per_day) parts.push(`hours per day ${formatFieldChange(c.hours_per_day)}`)
        if (c.working_week_changed) parts.push('working week changed')
        if (c.working_exceptions_changed) parts.push('extra working time changed')
        if (c.non_working_dates_added?.length) parts.push(`non-working dates added: ${c.non_working_dates_added.map(formatDate).join(', ')}`)
        if (c.non_working_dates_removed?.length) parts.push(`non-working dates removed: ${c.non_working_dates_removed.map(formatDate).join(', ')}`)
        return (
          <li key={`c${i}`}>
            Changed: <span className="font-medium">{c.name}</span>: {parts.join('; ') || 'details not given'}
          </li>
        )
      })}
      {ambiguous.map((n, i) => (
        <li key={`x${i}`} className="text-amber-800">
          Not compared: “{n}” is used by more than one calendar with different content.
        </li>
      ))}
    </ul>
  )
}

export function WbsSection({ diff }: { diff: WbsDiff }) {
  const added = diff.added ?? []
  const removed = diff.removed ?? []
  const renamed = diff.renamed ?? []
  if (!added.length && !removed.length && !renamed.length) return <p className="text-sm text-slate-500">No WBS changes.</p>
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm">
      {added.map((w, i) => (
        <li key={`a${i}`}>Added: {w.code} {text(w.name)}</li>
      ))}
      {removed.map((w, i) => (
        <li key={`r${i}`}>Removed: {w.code} {text(w.name)}</li>
      ))}
      {renamed.map((w, i) => (
        <li key={`n${i}`}>Renamed: {w.code}: {formatFieldChange(w.name)}</li>
      ))}
    </ul>
  )
}

