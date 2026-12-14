import { useMemo, useState } from 'react'
import type { ActivityChange } from '../types/api'
import {
  criticalChange,
  dateChange,
  finishSlip,
  formatCalendarDays,
  formatHours,
  formatHoursDifference,
  hoursChange,
} from '../lib/changes'
import { DASH, formatDateTime, text } from '../lib/format'
import type { IdDisplay } from '../lib/displayId'

interface Props {
  /** compare: version n against n-1. variance: current against the baseline in the file. */
  mode: 'compare' | 'variance'
  changes: ActivityChange[]
  selectedCode: string | null
  onSelect: (activityId: string) => void
  /** Text of the ID column (row numbers for MS Project files). Selection still uses activity_id. */
  ids: IdDisplay
}

type SortKey = 'slip' | 'id' | 'duration'

const NoChange = () => <span className="text-slate-400">no change</span>

/**
 * Edited: the backend says the planner changed this activity (change_source 'input').
 * Otherwise it was recalculated: "Moved as a result" only when the backend lists a start or
 * finish change for it, else only float or critical (or similar) changed.
 */
export function WhyBadge({ change }: { change: ActivityChange }) {
  if (change.change_source === 'input') {
    return <span className="rounded bg-amber-100 px-1.5 py-0.5 text-xs font-medium whitespace-nowrap text-amber-800">Edited</span>
  }
  const moved = dateChange(change.changes, 'start') != null || dateChange(change.changes, 'finish') != null
  return (
    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs whitespace-nowrap text-slate-700">
      {moved ? 'Moved as a result' : 'Float or critical changed'}
    </span>
  )
}

/** Numbers sort with nulls last whatever the direction. */
function compareNullable(a: number | null, b: number | null, dir: 1 | -1): number {
  if (a == null && b == null) return 0
  if (a == null) return 1
  if (b == null) return -1
  return (a - b) * dir
}

export default function ChangeTable({ mode, changes, selectedCode, onSelect, ids }: Props) {
  const [editedOnly, setEditedOnly] = useState(false)
  const [delayedOnly, setDelayedOnly] = useState(false)
  const [criticalOnly, setCriticalOnly] = useState(false)
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'slip', dir: -1 })
  const isCompare = mode === 'compare'

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase()
    const list = changes.filter((c) => {
      if (editedOnly && c.change_source !== 'input') return false
      if (delayedOnly && !((finishSlip(c) ?? 0) > 0)) return false
      if (criticalOnly && isCompare && criticalChange(c) == null) return false
      if (q && !ids.matches(c, q) && !(c.name ?? '').toLowerCase().includes(q)) return false
      return true
    })
    // By the ID shown, so the order matches what the user reads.
    const byId = (a: ActivityChange, b: ActivityChange) => ids.row(a).localeCompare(ids.row(b), undefined, { numeric: true })
    const durationDiff = (c: ActivityChange) => hoursChange(c.changes, 'original_duration')?.difference_hours ?? null
    return list.sort((a, b) => {
      const r =
        sort.key === 'slip'
          ? compareNullable(finishSlip(a), finishSlip(b), sort.dir)
          : sort.key === 'duration'
            ? compareNullable(durationDiff(a), durationDiff(b), sort.dir)
            : byId(a, b) * sort.dir
      return r || byId(a, b)
    })
  }, [changes, editedOnly, delayedOnly, criticalOnly, isCompare, search, sort, ids])

  const sortButton = (key: SortKey, label: string) => (
    <button
      type="button"
      className="inline-flex items-center gap-1 font-medium hover:text-slate-900"
      onClick={() => setSort((s) => (s.key === key ? { key, dir: s.dir === 1 ? -1 : 1 } : { key, dir: key === 'id' ? 1 : -1 }))}
    >
      {label}
      <span className="text-slate-400">{sort.key === key ? (sort.dir === -1 ? '▼' : '▲') : ''}</span>
    </button>
  )

  const fromTo = isCompare ? 'from → to' : 'baseline → current'
  const th = 'border-b border-slate-200 px-2 py-2 text-left align-bottom text-xs font-medium text-slate-600'
  const td = 'border-b border-slate-100 px-2 py-1.5 align-top'

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-4 text-sm">
        <label className="flex items-center gap-1.5">
          <input type="checkbox" checked={editedOnly} onChange={(e) => setEditedOnly(e.target.checked)} />
          Edited only
        </label>
        <label className="flex items-center gap-1.5">
          <input type="checkbox" checked={delayedOnly} onChange={(e) => setDelayedOnly(e.target.checked)} />
          Delayed only
        </label>
        {isCompare && (
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={criticalOnly} onChange={(e) => setCriticalOnly(e.target.checked)} />
            Critical changes only
          </label>
        )}
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={`Search ${ids.header} or name`}
          className="w-64 rounded border border-slate-300 px-2 py-1 text-sm"
          data-testid="change-search"
        />
        <span className="ml-auto text-xs text-slate-500" data-testid="change-count">
          Showing {rows.length} of {changes.length} changed activities
        </span>
      </div>

      <div className="overflow-x-auto rounded border border-slate-200">
        <table className="w-full text-sm">
          <thead className="bg-slate-50">
            <tr>
              <th className={th}>{sortButton('id', ids.header)}</th>
              <th className={th}>Name</th>
              <th className={th}>Why</th>
              <th className={th}>Finish ({fromTo})</th>
              <th className={`${th} text-right`}>{sortButton('slip', 'Finish slip (calendar days)')}</th>
              <th className={`${th} text-right`}>{sortButton('duration', 'Original duration change')}</th>
              {isCompare && <th className={th}>Total float ({fromTo}, h)</th>}
              {isCompare && <th className={th}>Critical change</th>}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td className="px-2 py-4 text-center text-slate-500" colSpan={isCompare ? 8 : 6}>
                  No activities match these filters.
                </td>
              </tr>
            )}
            {rows.map((c) => {
              const finish = dateChange(c.changes, 'finish')
              const slip = finish?.difference_calendar_days ?? null
              const duration = hoursChange(c.changes, 'original_duration')
              const float = hoursChange(c.changes, 'total_float')
              const crit = criticalChange(c)
              const selected = c.activity_id === selectedCode
              return (
                <tr
                  key={c.activity_id}
                  onClick={() => onSelect(c.activity_id)}
                  className={`cursor-pointer ${selected ? 'bg-blue-50' : 'hover:bg-slate-50'}`}
                  data-testid="change-row"
                  data-activity={c.activity_id}
                >
                  <td className={`${td} font-medium whitespace-nowrap`}>{ids.row(c)}</td>
                  <td className={td}>{text(c.name)}</td>
                  <td className={td}>
                    <WhyBadge change={c} />
                  </td>
                  <td className={`${td} whitespace-nowrap tabular-nums`}>
                    {finish ? `${formatDateTime(finish.from)} → ${formatDateTime(finish.to)}` : <NoChange />}
                  </td>
                  <td
                    className={`${td} text-right whitespace-nowrap tabular-nums ${
                      slip != null && slip > 0 ? 'font-semibold text-red-700' : slip != null && slip < 0 ? 'text-green-700' : ''
                    }`}
                  >
                    {finish ? formatCalendarDays(slip) : <NoChange />}
                  </td>
                  <td className={`${td} text-right whitespace-nowrap tabular-nums`}>
                    {duration ? (
                      <span title={`${formatHours(duration.from_hours)} → ${formatHours(duration.to_hours)}`}>
                        {formatHoursDifference(duration)}
                      </span>
                    ) : (
                      <NoChange />
                    )}
                  </td>
                  {isCompare && (
                    <td className={`${td} whitespace-nowrap tabular-nums`}>
                      {float ? `${formatHours(float.from_hours)} → ${formatHours(float.to_hours)}` : <NoChange />}
                    </td>
                  )}
                  {isCompare && (
                    <td className={`${td} whitespace-nowrap`}>
                      {crit === 'became' ? (
                        <span className="font-medium text-red-700">Became critical</span>
                      ) : crit === 'stopped' ? (
                        <span className="text-green-700">No longer critical</span>
                      ) : crit === 'changed' ? (
                        'Changed'
                      ) : (
                        <span className="text-slate-400">{DASH}</span>
                      )}
                    </td>
                  )}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
