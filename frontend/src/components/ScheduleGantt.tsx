import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import type { ComponentProps } from 'react'
import {
  Gantt,
  Tooltip,
  Willow,
  type IApi,
  type ICellProps,
  type IColumnConfig,
  type IInnerApi,
  type IScaleConfig,
  type ITask,
  type TID,
} from '@svar-ui/react-gantt'
import '@svar-ui/react-gantt/all.css'
import './gantt.css'
import type { Activity, Relationship } from '../types/api'
import { dateChange, formatCalendarDays } from '../lib/changes'
import {
  daysBetween,
  formatDateTime,
  formatDuration,
  formatLag,
  formatNumber,
  formatPercent,
  formatSigned,
  hoursToDays,
  text,
  toLocalDate,
} from '../lib/format'
import { metaOf, type ActivityMeta, type GanttLink, type GanttTask } from '../lib/toGantt'
import type { IdDisplay } from '../lib/displayId'

export type Zoom = 'day' | 'week' | 'month'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const monthYear = (d: Date) => `${MONTHS[d.getMonth()]} ${d.getFullYear()}`

interface ZoomConfig {
  scales: IScaleConfig[]
  cellWidth: number
  lengthUnit: 'hour' | 'day'
}

const ZOOMS: Record<Zoom, ZoomConfig> = {
  day: {
    scales: [
      { unit: 'month', step: 1, format: monthYear },
      { unit: 'day', step: 1, format: (d: Date) => String(d.getDate()) },
    ],
    cellWidth: 28,
    lengthUnit: 'hour',
  },
  week: {
    scales: [
      { unit: 'month', step: 1, format: monthYear },
      { unit: 'week', step: 1, format: (d: Date) => `${d.getDate()} ${MONTHS[d.getMonth()]}` },
    ],
    cellWidth: 64,
    lengthUnit: 'day',
  },
  month: {
    scales: [
      { unit: 'year', step: 1, format: (d: Date) => String(d.getFullYear()) },
      { unit: 'month', step: 1, format: (d: Date) => MONTHS[d.getMonth()] },
    ],
    cellWidth: 56,
    lengthUnit: 'day',
  },
}

type Row = { [key: string]: unknown }

const compareOf = (row: Row): ActivityMeta['compare'] | null => {
  const m = metaOf(row)
  return m?.kind === 'activity' ? (m.compare ?? null) : null
}

/** Compare mode: the ID plus an "Edited" badge for activities the planner changed. */
function ActivityIdCell({ row }: ICellProps) {
  const m = metaOf(row)
  if (!m) return null
  if (m.kind === 'wbs') return <span>{text(m.wbs.code)}</span>
  const edited = m.compare?.change?.change_source === 'input'
  return (
    <span className="inline-flex items-center gap-1">
      {m.displayId}
      {edited && <span className="rounded bg-amber-100 px-1 text-[10px] leading-4 font-semibold text-amber-800">Edited</span>}
      {m.compare?.isNew && <span className="rounded bg-sky-100 px-1 text-[10px] leading-4 font-semibold text-sky-800">New</span>}
    </span>
  )
}

/** Compare mode: finish slip from the backend; red when later, empty when unchanged. */
function SlipCell({ row }: ICellProps) {
  const c = compareOf(row)
  const slip = dateChange(c?.change?.changes, 'finish')?.difference_calendar_days
  if (slip == null) return null
  return <span className={slip > 0 ? 'font-semibold text-red-700' : ''}>{slip > 0 ? `+${slip}` : String(slip)}</span>
}

function buildColumns(
  hoursPerDay: number | null,
  hasBaseline: boolean,
  compareOn: boolean,
  idHeader: IdDisplay['header'],
): IColumnConfig[] {
  const unit = hoursPerDay ? 'd' : 'h'
  const activity = (row: Row): Activity | null => {
    const m = metaOf(row)
    return m?.kind === 'activity' ? m.activity : null
  }
  const columns: IColumnConfig[] = [
    {
      id: 'col_activity_id',
      header: idHeader,
      width: compareOn ? 190 : 150,
      sort: false,
      ...(compareOn && { cell: ActivityIdCell }),
      template: (_v: unknown, row: Row) => {
        const m = metaOf(row)
        if (!m) return ''
        return m.kind === 'activity' ? m.displayId : text(m.wbs.code)
      },
    },
    { id: 'text', header: 'Name', width: 220, sort: false },
    {
      id: 'col_start',
      header: 'Start',
      width: 118,
      align: 'center',
      sort: false,
      template: (_v: unknown, row: Row) => {
        const m = metaOf(row)
        if (!m) return ''
        return formatDateTime(m.kind === 'activity' ? m.activity.start : m.start)
      },
    },
    {
      id: 'col_finish',
      header: 'Finish',
      width: 118,
      align: 'center',
      sort: false,
      template: (_v: unknown, row: Row) => {
        const m = metaOf(row)
        if (!m) return ''
        return formatDateTime(m.kind === 'activity' ? m.activity.finish : m.finish)
      },
    },
    ...(compareOn
      ? [
          {
            id: 'col_prev_finish',
            header: 'Previous finish',
            width: 130,
            align: 'center' as const,
            sort: false,
            template: (_v: unknown, row: Row) => {
              const m = metaOf(row)
              if (m?.kind !== 'activity' || !m.compare) return ''
              if (m.compare.isNew) return 'new'
              const finish = dateChange(m.compare.change?.changes, 'finish')
              // Unchanged finish: the previous finish is the current one.
              return formatDateTime(finish ? finish.from : m.activity.finish)
            },
          },
          {
            id: 'col_slip',
            header: 'Slip (cal. days)',
            width: 110,
            align: 'right' as const,
            sort: false,
            cell: SlipCell,
          },
        ]
      : []),
    {
      id: 'col_duration',
      header: `Duration (${unit})`,
      width: 104,
      align: 'right',
      sort: false,
      template: (_v: unknown, row: Row) => {
        const a = activity(row)
        return a ? formatNumber(hoursToDays(a.original_duration_hours, hoursPerDay)) : ''
      },
    },
    {
      id: 'col_total_float',
      header: `Total Float (${unit})`,
      width: 118,
      align: 'right',
      sort: false,
      template: (_v: unknown, row: Row) => {
        const a = activity(row)
        return a ? formatNumber(hoursToDays(a.total_float_hours, hoursPerDay)) : ''
      },
    },
  ]
  if (hasBaseline) {
    columns.push(
      {
        id: 'col_bl_start',
        header: 'BL Start',
        width: 118,
        align: 'center',
        sort: false,
        template: (_v: unknown, row: Row) => {
          const a = activity(row)
          return a ? formatDateTime(a.baseline_start) : ''
        },
      },
      {
        id: 'col_bl_finish',
        header: 'BL Finish',
        width: 118,
        align: 'center',
        sort: false,
        template: (_v: unknown, row: Row) => {
          const a = activity(row)
          return a ? formatDateTime(a.baseline_finish) : ''
        },
      },
      {
        id: 'col_variance',
        header: 'Variance (d)',
        width: 90,
        align: 'right',
        sort: false,
        template: (_v: unknown, row: Row) => {
          const a = activity(row)
          return a ? formatSigned(daysBetween(a.finish, a.baseline_finish)) : ''
        },
      },
    )
  }
  return columns
}

/**
 * Ghost of the previous start/finish, positioned relative to the current bar.
 * Uses the same formula SVAR uses for bars (_scales.diff × cellWidth), so it lines up at every zoom.
 */
function GhostBar({ meta, data, api }: { meta: ActivityMeta; data: ITask; api: IInnerApi }) {
  const change = meta.compare?.change
  if (!change) return null
  const startChange = dateChange(change.changes, 'start')
  const finishChange = dateChange(change.changes, 'finish')
  if (!startChange && !finishChange) return null
  const prevStart = toLocalDate(startChange ? startChange.from : meta.activity.start)
  const prevFinish = toLocalDate(finishChange ? finishChange.from : meta.activity.finish)
  const state = api.getState()
  const scales = state._scales
  const cellWidth = state.cellWidth
  const barX: unknown = data.$x
  if (!prevStart || !scales || cellWidth == null || typeof barX !== 'number') return null
  const x = Math.round(scales.diff(prevStart, scales.start, scales.lengthUnit) * cellWidth)
  const title = `Previous: ${formatDateTime(startChange?.from ?? meta.activity.start)} → ${formatDateTime(finishChange?.from ?? meta.activity.finish)}`
  if (meta.activity.is_milestone) {
    // SVAR shifts a milestone's $x left by half its size; x - barX is the old point inside the bar box.
    return <div className="ghost-bar ghost-milestone" style={{ left: x - barX - 4 }} title={title} />
  }
  if (!prevFinish) return null
  const width = Math.max(2, Math.round(scales.diff(prevFinish, prevStart, scales.lengthUnit, true) * cellWidth))
  return <div className="ghost-bar" style={{ left: x - barX, width }} title={title} />
}

/** Bar content. Adds the marker classes the CSS uses to colour critical and edited bars. */
function BarTemplate({ data, api }: { data: ITask; api: IInnerApi }) {
  const meta = metaOf(data)
  if (!meta) return null
  if (meta.kind === 'wbs') {
    return <div className={`bar-tpl${meta.empty ? ' is-empty' : ''}`}>{data.text}</div>
  }
  const edited = meta.compare?.change?.change_source === 'input'
  const cls = `bar-tpl${meta.activity.critical ? ' is-critical' : ''}${edited ? ' is-edited' : ''}`
  const ghost = meta.compare ? <GhostBar meta={meta} data={data} api={api} /> : null
  if (meta.activity.is_milestone) {
    return (
      <>
        <div className={cls} />
        <div className="wx-text-out">{data.text}</div>
        {ghost}
      </>
    )
  }
  return (
    <>
      <div className={cls}>{data.text}</div>
      {ghost}
    </>
  )
}

interface TooltipData {
  relationshipByLinkId: Map<string, Relationship>
  activityById: Map<number, Activity>
  hoursPerDay: number | null
  ids: IdDisplay
}

const TooltipContext = createContext<TooltipData | null>(null)

type TooltipContentProps = ComponentProps<NonNullable<ComponentProps<typeof Tooltip>['content']>>

function TooltipLine({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex gap-3">
      <span className="w-20 shrink-0 text-slate-500">{label}</span>
      <span className="font-medium text-slate-800">{value}</span>
    </div>
  )
}

function GanttTooltip({ data }: TooltipContentProps) {
  const ctx = useContext(TooltipContext)
  if (!ctx) return null
  const box = 'rounded border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg'

  if ('task' in data) {
    const meta = metaOf(data.task)
    if (!meta) return null
    if (meta.kind === 'wbs') {
      return (
        <div className={box}>
          <div className="mb-1 font-semibold text-slate-900">
            {text(meta.wbs.code)} · {text(meta.wbs.name)}
          </div>
          <TooltipLine label="Start" value={formatDateTime(meta.start)} />
          <TooltipLine label="Finish" value={formatDateTime(meta.finish)} />
        </div>
      )
    }
    const a = meta.activity
    const cmp = meta.compare
    const prevStart = dateChange(cmp?.change?.changes, 'start')
    const prevFinish = dateChange(cmp?.change?.changes, 'finish')
    return (
      <div className={box}>
        <div className="mb-1 font-semibold text-slate-900">
          {meta.displayId} · {text(a.name)}
        </div>
        <TooltipLine label="Start" value={formatDateTime(a.start)} />
        <TooltipLine label="Finish" value={formatDateTime(a.finish)} />
        {cmp && cmp.isNew && <TooltipLine label="Previous" value="not in the previous version" />}
        {cmp && !cmp.isNew && (prevStart || prevFinish) && (
          <>
            <TooltipLine label="Prev. start" value={formatDateTime(prevStart ? prevStart.from : a.start)} />
            <TooltipLine label="Prev. finish" value={formatDateTime(prevFinish ? prevFinish.from : a.finish)} />
            <TooltipLine label="Finish slip" value={formatCalendarDays(prevFinish?.difference_calendar_days)} />
          </>
        )}
        {cmp?.change?.change_source === 'input' && <div className="font-semibold text-amber-700">Edited in this version</div>}
        <TooltipLine label="Duration" value={formatDuration(a.original_duration_hours, ctx.hoursPerDay)} />
        <TooltipLine label="% complete" value={formatPercent(a.percent_complete)} />
        <TooltipLine label="Total float" value={formatDuration(a.total_float_hours, ctx.hoursPerDay)} />
        {a.critical && <div className="mt-1 font-semibold text-red-600">Critical</div>}
      </div>
    )
  }

  if ('link' in data) {
    const rel = data.link.id != null ? ctx.relationshipByLinkId.get(String(data.link.id)) : undefined
    if (!rel) return null
    const name = (id: number | null | undefined) =>
      id != null ? (ctx.activityById.get(id)?.name ?? null) : null
    const idText = (id: number | null | undefined, code: string | null | undefined) => {
      const act = id != null ? ctx.activityById.get(id) : undefined
      return act ? ctx.ids.row(act) : ctx.ids.code(code)
    }
    return (
      <div className={box}>
        <div className="mb-1 font-semibold text-slate-900">
          {idText(rel.predecessor_id, rel.predecessor_activity_id)} → {idText(rel.successor_id, rel.successor_activity_id)}
        </div>
        <TooltipLine label="From" value={text(name(rel.predecessor_id))} />
        <TooltipLine label="To" value={text(name(rel.successor_id))} />
        <TooltipLine label="Type" value={rel.type} />
        <TooltipLine label="Lag" value={formatLag(rel.lag, rel.lag_unit, rel.lag_hours, ctx.hoursPerDay)} />
      </div>
    )
  }
  return null
}

export interface ScheduleGanttProps {
  tasks: GanttTask[]
  links: GanttLink[]
  relationshipByLinkId: Map<string, Relationship>
  activityById: Map<number, Activity>
  hoursPerDay: number | null
  hasBaseline: boolean
  /** Header and text of the ID column (row numbers for MS Project files). */
  ids: IdDisplay
  /** Adds the "Previous finish" and "Slip" columns; rows must carry compare data. */
  compareOn: boolean
  zoom: Zoom
  /** Task id of the selected activity (e.g. "act-87771"), or null. */
  selectedId: string | null
  onSelect: (taskId: string) => void
  /** Called when the user opens or closes a WBS row. */
  onToggle: (taskId: string, open: boolean) => void
}

export default function ScheduleGantt(props: ScheduleGanttProps) {
  const { tasks, links, hoursPerDay, hasBaseline, compareOn, zoom, selectedId, ids } = props
  const [api, setApi] = useState<IApi | null>(null)

  // Handlers are registered once in init(); they read the latest props from refs.
  const onSelectRef = useRef(props.onSelect)
  const onToggleRef = useRef(props.onToggle)
  useEffect(() => {
    onSelectRef.current = props.onSelect
    onToggleRef.current = props.onToggle
  })

  const init = useCallback((gantt: IApi) => {
    gantt.on('select-task', (ev: { id: TID }) => onSelectRef.current(String(ev.id)))
    gantt.on('open-task', (ev: { id: TID; mode: boolean }) => onToggleRef.current(String(ev.id), ev.mode))
    setApi(gantt)
  }, [])

  // Every prop change re-creates SVAR's internal state, so keep props stable.
  const columns = useMemo(
    () => buildColumns(hoursPerDay, hasBaseline, compareOn, ids.header),
    [hoursPerDay, hasBaseline, compareOn, ids.header],
  )
  const z = ZOOMS[zoom]

  // Keep SVAR's row highlight in step with the side panel (also after a re-init).
  useEffect(() => {
    if (!api || !selectedId) return
    if (!tasks.some((t) => t.id === selectedId)) return
    const current = api.getState().selected
    if (current?.length === 1 && String(current[0]) === selectedId) return
    api.exec('select-task', { id: selectedId, show: true })
  }, [api, selectedId, tasks, zoom])

  const tooltipData = useMemo<TooltipData>(
    () => ({
      relationshipByLinkId: props.relationshipByLinkId,
      activityById: props.activityById,
      hoursPerDay,
      ids,
    }),
    [props.relationshipByLinkId, props.activityById, hoursPerDay, ids],
  )

  return (
    <TooltipContext.Provider value={tooltipData}>
      <Willow>
        <div className="schedule-gantt">
          <Tooltip api={api ?? undefined} content={GanttTooltip}>
            <Gantt
              init={init}
              readonly
              tasks={tasks}
              links={links}
              columns={columns}
              scales={z.scales}
              cellWidth={z.cellWidth}
              lengthUnit={z.lengthUnit}
              gridWidth={compareOn ? 900 : 640}
              cellHeight={32}
              scaleHeight={28}
              taskTemplate={BarTemplate}
            />
          </Tooltip>
        </div>
      </Willow>
    </TooltipContext.Provider>
  )
}
