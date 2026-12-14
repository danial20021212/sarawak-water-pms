// Pieces of the Dashboard tab. They only format what the backend returns: no status, slip,
// count, percentage or sentence is worked out here. Widths and positions are drawing only.
import type { ReactNode } from 'react'
import type {
  DashboardAttention,
  DashboardMilestone,
  DashboardProgressBuckets,
  DashboardVersionHistory,
  PortfolioItem,
  ScheduleStatus,
} from '../types/api'
import { formatDate, text, toLocalDate } from '../lib/format'
import type { IdDisplay } from '../lib/displayId'
import { STATUS, ageText, changeDays } from '../lib/dashboardText'

export function StatusPill({ status, large }: { status: ScheduleStatus; large?: boolean }) {
  const s = STATUS[status]
  return (
    <span
      className={`inline-block rounded-full font-semibold whitespace-nowrap ring-1 ${s.pill} ${
        large ? 'px-3 py-1 text-sm' : 'px-2 py-0.5 text-xs'
      }`}
      data-testid="status-pill"
    >
      {s.label}
    </span>
  )
}

// ---------------------------------------------------------------- portfolio card

export function PortfolioCard({ item, selected, onClick }: { item: PortfolioItem; selected: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={selected}
      className={`w-72 shrink-0 rounded border bg-white px-3 py-2 text-left hover:border-blue-400 ${
        selected ? 'border-blue-500 ring-2 ring-blue-200' : 'border-slate-200'
      }`}
      data-testid="portfolio-card"
      data-project={item.project.id}
    >
      <div className="flex items-start justify-between gap-2">
        {/* Up to two lines; the full name stays in the tooltip. */}
        <span
          className="line-clamp-2 min-w-0 text-sm leading-snug font-semibold break-words text-slate-900"
          title={item.project.name ?? undefined}
          data-testid="card-name"
        >
          {text(item.project.name)}
        </span>
        <span className="shrink-0">
          <StatusPill status={item.schedule_status} />
        </span>
      </div>
      <dl className="mt-1.5 space-y-0.5 text-xs">
        <Row label="Planned finish" value={formatDate(item.planned_finish)} />
        <Row label="Data date" value={`${formatDate(item.data_date)} ${ageText(item.data_age_days)}`.trim()} />
        <Row label="Critical activities" value={text(item.critical_count)} />
        <Row label="Finishing later" value={text(item.delayed_count)} />
        <Row label="Latest version" value={`Version ${item.latest_version}`} />
      </dl>
    </button>
  )
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-2">
      <dt className="text-slate-500">{label}</dt>
      <dd className="font-medium text-slate-800 tabular-nums">{value}</dd>
    </div>
  )
}

// ---------------------------------------------------------------- tiles and sections

export function Tile({
  title,
  value,
  helper,
  valueClass,
  testId,
  children,
}: {
  title: string
  value: ReactNode
  helper: ReactNode
  valueClass?: string
  testId?: string
  children?: ReactNode
}) {
  return (
    <div className="min-w-[180px] flex-1 rounded border border-slate-200 bg-white px-3 py-2" data-testid={testId}>
      <div className="text-xs text-slate-500">{title}</div>
      <div className={`text-xl font-semibold tabular-nums ${valueClass ?? 'text-slate-900'}`} data-testid={testId && `${testId}-value`}>
        {value}
      </div>
      <div className="mt-0.5 text-xs text-slate-600">{helper}</div>
      {children}
    </div>
  )
}

export function Panel({ title, children, testId, action }: { title: string; children: ReactNode; testId?: string; action?: ReactNode }) {
  return (
    <section className="rounded border border-slate-200 bg-white px-4 py-3" data-testid={testId}>
      <div className="mb-2 flex items-baseline justify-between gap-3">
        <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

const badge = 'rounded px-1.5 py-0.5 text-xs font-medium whitespace-nowrap'

// ---------------------------------------------------------------- finish date chart

/**
 * Finish date per version, in plain SVG. Positions are drawing only; the dates and the changes
 * between points are the backend's.
 */
export function FinishChart({ versions, selected }: { versions: DashboardVersionHistory[]; selected: number }) {
  const W = 640
  const H = 230
  const left = 56
  const right = 40
  const top = 34
  const bottom = 40
  const plotW = W - left - right
  const plotH = H - top - bottom

  const points = versions.map((v) => ({ v, date: toLocalDate(v.project_finish) }))
  const times = points.flatMap((p) => (p.date ? [p.date.getTime()] : []))
  const min = times.length ? Math.min(...times) : 0
  const max = times.length ? Math.max(...times) : 0
  const xOf = (i: number) => (versions.length === 1 ? left + plotW / 2 : left + (plotW * i) / (versions.length - 1))
  // Later dates higher up; a flat line sits in the middle.
  const yOf = (t: number) => (max === min ? top + plotH / 2 : top + ((max - t) / (max - min)) * plotH)

  const drawn = points.map((p, i) => (p.date ? { ...p, x: xOf(i), y: yOf(p.date.getTime()) } : null))
  const line = drawn.filter((p) => p != null)
  const label = `Project finish date by version: ${versions
    .map((v) => `version ${v.number}, ${formatDate(v.project_finish)}`)
    .join('; ')}.`

  // Faint guide lines at the earliest and latest finish. No tick labels: every point carries its date.
  const yTicks = [...new Set([max, min])].filter(() => times.length > 0)

  return (
    <div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-auto w-full max-w-3xl"
        role="img"
        aria-label={label}
        data-testid="finish-chart"
      >
        <title>{label}</title>
        {/* axes */}
        <line x1={left} y1={top - 10} x2={left} y2={top + plotH} stroke="#cbd5e1" />
        <line x1={left} y1={top + plotH} x2={left + plotW} y2={top + plotH} stroke="#cbd5e1" />
        {yTicks.map((t) => (
          <line key={t} x1={left - 4} x2={left + plotW} y1={yOf(t)} y2={yOf(t)} stroke="#f1f5f9" />
        ))}
        <text x={left - 8} y={top - 16} textAnchor="end" className="fill-slate-500 text-[11px]">
          Finish
        </text>
        {versions.map((v, i) => (
          <text
            key={v.number}
            x={xOf(i)}
            y={top + plotH + 18}
            textAnchor="middle"
            className={`text-[11px] ${v.number === selected ? 'fill-slate-900 font-semibold' : 'fill-slate-500'}`}
          >
            {`v${v.number}`}
          </text>
        ))}
        <text x={left + plotW / 2} y={H - 4} textAnchor="middle" className="fill-slate-500 text-[11px]">
          Version
        </text>
        {/* line and the change between neighbouring points */}
        {line.length > 1 && (
          <polyline
            points={line.map((p) => `${p.x},${p.y}`).join(' ')}
            fill="none"
            stroke="#2563eb"
            strokeWidth={2}
          />
        )}
        {drawn.map((p, i) => {
          const prev = i > 0 ? drawn[i - 1] : null
          if (!p || !prev) return null
          const change = p.v.finish_change_days
          const color = change != null && change > 0 ? 'fill-red-700' : change != null && change < 0 ? 'fill-green-700' : 'fill-slate-500'
          return (
            <text
              key={`c${p.v.number}`}
              x={(p.x + prev.x) / 2}
              y={(p.y + prev.y) / 2 - 14}
              textAnchor="middle"
              // White outline behind the text so it stays readable over the line and grid.
              stroke="#ffffff"
              strokeWidth={4}
              strokeLinejoin="round"
              paintOrder="stroke"
              className={`text-[11px] font-semibold ${color}`}
              data-testid="chart-change"
            >
              {changeDays(change)}
            </text>
          )
        })}
        {drawn.map((p) =>
          p ? (
            <g key={p.v.number} data-testid="chart-point">
              <circle cx={p.x} cy={p.y} r={p.v.number === selected ? 5.5 : 4} fill={p.v.number === selected ? '#1d4ed8' : '#60a5fa'} />
              <text x={p.x} y={p.y - 10} textAnchor="middle" className="fill-slate-800 text-[11px] font-medium">
                {formatDate(p.v.project_finish)}
              </text>
            </g>
          ) : null,
        )}
      </svg>
      {versions.length === 1 && (
        <p className="text-sm text-slate-500" data-testid="chart-single">
          Add another version to see how the finish date moves.
        </p>
      )}
      {versions.some((v) => v.project_finish == null) && (
        <p className="text-xs text-slate-500">Versions without a finish date have no point.</p>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- needs attention

export function AttentionList({ items, ids, hasReference }: { items: DashboardAttention[]; ids: IdDisplay; hasReference: boolean }) {
  if (!hasReference) return <p className="text-sm text-slate-500" data-testid="attention-empty">Nothing to compare with yet.</p>
  if (items.length === 0) {
    return <p className="text-sm text-slate-500" data-testid="attention-empty">No activity finishes later than before.</p>
  }
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="text-left text-xs text-slate-500">
          <th className="pr-3 pb-1 font-normal whitespace-nowrap">{ids.header}</th>
          <th className="pr-3 pb-1 font-normal">Activity</th>
          <th className="pb-1 text-right font-normal whitespace-nowrap">Finish moved</th>
          <th className="pb-1 pl-3 font-normal">Why</th>
        </tr>
      </thead>
      <tbody>
        {items.map((a) => (
          <tr key={a.activity_id} className="border-t border-slate-100 align-top" data-testid="attention-row">
            <td className="py-1 pr-3 font-medium whitespace-nowrap">{ids.row(a)}</td>
            <td className="py-1 pr-3">{text(a.name)}</td>
            <td className="py-1 text-right font-semibold whitespace-nowrap text-red-700 tabular-nums">
              {changeDays(a.finish_slip_days)}
            </td>
            <td className="py-1 pl-3">
              <span className="flex flex-wrap gap-1">
                {a.change_source === 'input' ? (
                  <span className={`${badge} bg-amber-100 text-amber-800`}>Edited</span>
                ) : (
                  <span className={`${badge} bg-slate-100 text-slate-700`}>Moved as a result</span>
                )}
                {a.became_critical === true && <span className={`${badge} bg-red-100 text-red-700`}>Became critical</span>}
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// ---------------------------------------------------------------- milestones

export function MilestoneList({
  items,
  ids,
  total,
  complete,
  referenceName,
}: {
  items: DashboardMilestone[]
  ids: IdDisplay
  total: number
  complete: number
  referenceName: string | null
}) {
  return (
    <div className="space-y-2">
      <p className="text-sm text-slate-700" data-testid="milestones-count">
        {complete} of {total} {total === 1 ? 'milestone' : 'milestones'} complete
      </p>
      {items.length === 0 ? (
        <p className="text-sm text-slate-500" data-testid="milestones-empty">
          {total > 0 && complete === total ? 'All milestones are complete.' : 'No upcoming milestones.'}
        </p>
      ) : (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-slate-500">
              <th className="pr-3 pb-1 font-normal whitespace-nowrap">{ids.header}</th>
              <th className="pr-3 pb-1 font-normal">Milestone</th>
              <th className="pr-3 pb-1 font-normal">Finish</th>
              <th className="pb-1 text-right font-normal">{referenceName ? `Change vs ${referenceName}` : 'Change'}</th>
              <th className="pb-1 pl-3 font-normal" />
            </tr>
          </thead>
          <tbody>
            {items.map((m, i) => (
              <tr key={`${m.activity_id ?? ''}-${i}`} className="border-t border-slate-100 align-top" data-testid="milestone-row">
                <td className="py-1 pr-3 font-medium whitespace-nowrap">{ids.row(m)}</td>
                <td className="py-1 pr-3">{text(m.name)}</td>
                <td className="py-1 pr-3 whitespace-nowrap tabular-nums">{formatDate(m.finish)}</td>
                <td
                  className={`py-1 text-right whitespace-nowrap tabular-nums ${
                    m.finish_change_days != null && m.finish_change_days > 0 ? 'font-semibold text-red-700' : ''
                  }`}
                >
                  {changeDays(m.finish_change_days)}
                </td>
                <td className="py-1 pl-3">
                  <span className="flex flex-wrap gap-1">
                    {m.overdue === true && <span className={`${badge} bg-red-600 text-white`}>Overdue</span>}
                    {m.critical && <span className={`${badge} bg-red-100 text-red-700`}>Critical</span>}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- progress

const BUCKETS: { key: keyof DashboardProgressBuckets; label: string; color: string }[] = [
  { key: 'complete', label: 'Complete', color: 'bg-green-600' },
  { key: 'in_progress', label: 'In progress', color: 'bg-blue-500' },
  { key: 'not_started', label: 'Not started', color: 'bg-slate-300' },
  { key: 'unknown', label: 'No progress in the file', color: 'bg-amber-200' },
]

export function ProgressBar({ buckets }: { buckets: DashboardProgressBuckets }) {
  // The sum is only used to size the segments.
  const total = BUCKETS.reduce((n, b) => n + buckets[b.key], 0)
  const label = BUCKETS.map((b) => `${b.label}: ${buckets[b.key]}`).join(', ')
  return (
    <div className="space-y-2">
      <div className="flex h-5 w-full overflow-hidden rounded bg-slate-100" role="img" aria-label={label} data-testid="progress-bar">
        {total > 0 &&
          BUCKETS.map((b) =>
            buckets[b.key] > 0 ? (
              <div key={b.key} className={b.color} style={{ width: `${(buckets[b.key] / total) * 100}%` }} title={`${b.label}: ${buckets[b.key]}`} />
            ) : null,
          )}
      </div>
      <ul className="flex flex-wrap gap-x-5 gap-y-1 text-sm" data-testid="progress-legend">
        {BUCKETS.map((b) => (
          <li key={b.key} className="flex items-center gap-1.5">
            <span className={`inline-block h-3 w-3 rounded-sm ${b.color}`} />
            <span className="text-slate-600">{b.label}</span>
            <span className="font-semibold text-slate-900 tabular-nums">{buckets[b.key]}</span>
          </li>
        ))}
      </ul>
      <p className="text-xs text-slate-500">Activities, not counting milestones.</p>
    </div>
  )
}

// ---------------------------------------------------------------- version history

export function VersionHistory({ versions, selected }: { versions: DashboardVersionHistory[]; selected: number }) {
  const first = versions[0]?.number
  return (
    <ul className="divide-y divide-slate-100 text-sm" data-testid="version-history">
      {versions.map((v) => (
        <li
          key={v.number}
          className={`py-1.5 ${v.number === selected ? 'font-medium text-slate-900' : 'text-slate-700'}`}
          data-testid="history-row"
        >
          {[
            `v${v.number}`,
            v.label || v.source_file,
            `data date ${formatDate(v.data_date)}`,
            `finish ${formatDate(v.project_finish)}`,
            ...(v.number === first
              ? ['first version']
              : [changeDays(v.finish_change_days), `${text(v.changed_count)} changed, ${text(v.edited_count)} edited`]),
          ].join(' · ')}
        </li>
      ))}
    </ul>
  )
}
