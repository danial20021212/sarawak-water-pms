import type { Zoom } from './ScheduleGantt'

interface Props {
  zoom: Zoom
  onZoom: (zoom: Zoom) => void
  onExpandAll: () => void
  onCollapseAll: () => void
  criticalOnly: boolean
  onCriticalOnly: (value: boolean) => void
  search: string
  onSearch: (value: string) => void
  /** "ID" for MS Project row numbers, else "Activity ID". */
  idHeader: string
  shown: { activities: number; milestones: number; critical: number; wbs: number; links: number }
  /** "Show changes vs previous version": null when the selected import has no previous version. */
  compare: { on: boolean; onChange: (on: boolean) => void; note: string | null } | null
}

const ZOOMS: { id: Zoom; label: string }[] = [
  { id: 'day', label: 'Day' },
  { id: 'week', label: 'Week' },
  { id: 'month', label: 'Month' },
]

const button = 'rounded border border-slate-300 bg-white px-2.5 py-1 text-sm text-slate-700 hover:bg-slate-50'

export default function GanttToolbar(props: Props) {
  const { shown } = props
  return (
    <div className="flex flex-wrap items-center gap-3">
      <div className="inline-flex overflow-hidden rounded border border-slate-300" role="group" aria-label="Zoom">
        {ZOOMS.map((z) => (
          <button
            key={z.id}
            type="button"
            onClick={() => props.onZoom(z.id)}
            aria-pressed={props.zoom === z.id}
            className={`px-3 py-1 text-sm ${
              props.zoom === z.id ? 'bg-slate-800 text-white' : 'bg-white text-slate-700 hover:bg-slate-50'
            }`}
          >
            {z.label}
          </button>
        ))}
      </div>
      <button type="button" className={button} onClick={props.onExpandAll}>
        Expand all
      </button>
      <button type="button" className={button} onClick={props.onCollapseAll}>
        Collapse all
      </button>
      <label className="flex items-center gap-1.5 text-sm text-slate-700">
        <input
          type="checkbox"
          checked={props.criticalOnly}
          onChange={(e) => props.onCriticalOnly(e.target.checked)}
        />
        Critical only
      </label>
      {props.compare && (
        <label className="flex items-center gap-1.5 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={props.compare.on}
            onChange={(e) => props.compare?.onChange(e.target.checked)}
            data-testid="compare-toggle"
          />
          Show changes vs previous version
          {props.compare.note && <span className="text-xs text-slate-500">({props.compare.note})</span>}
        </label>
      )}
      <input
        type="search"
        value={props.search}
        onChange={(e) => props.onSearch(e.target.value)}
        placeholder={`Search ${props.idHeader} or name`}
        className="w-64 rounded border border-slate-300 px-2 py-1 text-sm"
      />
      <div className="ml-auto text-xs text-slate-500" data-testid="shown-counts">
        Showing {shown.activities} activities ({shown.milestones} milestones, {shown.critical} critical) · {shown.wbs}{' '}
        WBS · {shown.links} links
      </div>
    </div>
  )
}
