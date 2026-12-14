import type { ReactNode } from 'react'
import type { Activity, ActivityChange, Calendar, Relationship, WbsNode } from '../types/api'
import { fieldLabel, formatFieldChange } from '../lib/changes'
import { WhyBadge } from './ChangeTable'
import type { IdDisplay } from '../lib/displayId'
import {
  daysBetween,
  formatDateTime,
  formatDurationLong,
  formatLag,
  formatPercent,
  formatSigned,
  humanize,
  text,
} from '../lib/format'

interface Props {
  activity: Activity
  relationships: Relationship[]
  activityById: Map<number, Activity>
  wbsById: Map<number, WbsNode>
  calendarById: Map<number, Calendar>
  hoursPerDay: number | null
  hasBaseline: boolean
  onSelectActivity: (uniqueId: number) => void
  onClose: () => void
  /** ID text (row numbers for MS Project files). */
  ids: IdDisplay
  /** Changes of this activity from a comparison, shown at the top of the panel. */
  change?: { heading: string; change: ActivityChange }
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-t border-slate-200 px-4 py-3">
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">{title}</h3>
      {children}
    </section>
  )
}

function Field({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex justify-between gap-3 py-0.5 text-sm">
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-right font-medium text-slate-800">{value}</dd>
    </div>
  )
}

function DateRow({ label, start, finish }: { label: string; start?: string | null; finish?: string | null }) {
  return (
    <tr>
      <td className="py-0.5 pr-2 text-slate-500">{label}</td>
      <td className="py-0.5 pr-2 font-medium text-slate-800 tabular-nums">{formatDateTime(start)}</td>
      <td className="py-0.5 font-medium text-slate-800 tabular-nums">{formatDateTime(finish)}</td>
    </tr>
  )
}

export default function ActivityPanel(props: Props) {
  const { activity: a, relationships, activityById, hoursPerDay } = props
  const wbs = a.wbs_id != null ? props.wbsById.get(a.wbs_id) : undefined
  const calendar = a.calendar_id != null ? props.calendarById.get(a.calendar_id) : undefined
  const predecessors = relationships.filter((r) => r.successor_id != null && r.successor_id === a.unique_id)
  const successors = relationships.filter((r) => r.predecessor_id != null && r.predecessor_id === a.unique_id)

  const relList = (rels: Relationship[], side: 'predecessor' | 'successor') => {
    if (rels.length === 0) return <p className="text-sm text-slate-400">None</p>
    return (
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-slate-500">
            <th className="pb-1 font-normal">Activity</th>
            <th className="pb-1 font-normal">Type</th>
            <th className="pb-1 font-normal">Lag</th>
          </tr>
        </thead>
        <tbody>
          {rels.map((r, i) => {
            const otherId = side === 'predecessor' ? r.predecessor_id : r.successor_id
            const otherCode = side === 'predecessor' ? r.predecessor_activity_id : r.successor_activity_id
            const other = otherId != null ? activityById.get(otherId) : undefined
            return (
              <tr key={r.unique_id ?? i} className="align-top">
                <td className="py-0.5 pr-2">
                  {otherId != null && other ? (
                    <button
                      type="button"
                      className="text-left text-blue-700 hover:underline"
                      onClick={() => props.onSelectActivity(otherId)}
                      title={other.name ?? undefined}
                    >
                      <span className="font-medium">{props.ids.row(other)}</span>
                      {other.critical && <span className="ml-1 text-red-600">●</span>}
                      <span className="block text-xs text-slate-500">{text(other.name)}</span>
                    </button>
                  ) : (
                    props.ids.code(otherCode)
                  )}
                </td>
                <td className="py-0.5 pr-2 font-medium">{r.type}</td>
                <td className="py-0.5 tabular-nums">{formatLag(r.lag, r.lag_unit, r.lag_hours, hoursPerDay)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    )
  }

  return (
    <aside className="flex h-full w-[380px] shrink-0 flex-col border-l border-slate-200 bg-white">
      <header className="flex items-start justify-between gap-2 px-4 py-3">
        <div className="min-w-0">
          <div className="text-xs font-medium text-slate-500" data-testid="panel-id">
            {props.ids.rowNumbers ? `ID ${props.ids.row(a)}` : text(a.activity_id)}
          </div>
          <h2 className="text-base font-semibold text-slate-900">{text(a.name)}</h2>
          <div className="mt-1 flex flex-wrap gap-1 text-xs">
            {a.critical && <span className="rounded bg-red-100 px-1.5 py-0.5 font-medium text-red-700">Critical</span>}
            {a.is_milestone && <span className="rounded bg-slate-200 px-1.5 py-0.5 font-medium text-slate-700">Milestone</span>}
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">{humanize(a.status)}</span>
          </div>
        </div>
        <button
          type="button"
          onClick={props.onClose}
          className="rounded px-2 py-1 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
          aria-label="Close details"
        >
          ✕
        </button>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {props.change && <ChangeSection heading={props.change.heading} change={props.change.change} ids={props.ids} />}
        <Section title="General">
          <dl>
            <Field label="Unique ID" value={text(a.unique_id)} />
            <Field label="Type" value={humanize(a.type)} />
            <Field label="Status" value={humanize(a.status)} />
            <Field label="WBS" value={wbs ? `${text(wbs.code)} · ${text(wbs.name)}` : text(a.wbs_code)} />
            <Field label="Calendar" value={calendar ? text(calendar.name) : text(a.calendar_id)} />
          </dl>
        </Section>

        <Section title="Dates">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-slate-500">
                <th className="pb-1 font-normal" />
                <th className="pb-1 font-normal">Start</th>
                <th className="pb-1 font-normal">Finish</th>
              </tr>
            </thead>
            <tbody>
              <DateRow label="Current" start={a.start} finish={a.finish} />
              <DateRow label="Planned" start={a.planned_start} finish={a.planned_finish} />
              <DateRow label="Early" start={a.early_start} finish={a.early_finish} />
              <DateRow label="Late" start={a.late_start} finish={a.late_finish} />
              <DateRow label="Actual" start={a.actual_start} finish={a.actual_finish} />
              {props.hasBaseline && <DateRow label="Baseline" start={a.baseline_start} finish={a.baseline_finish} />}
            </tbody>
          </table>
          {props.hasBaseline && (
            <dl className="mt-2">
              <Field label="Finish variance" value={`${formatSigned(daysBetween(a.finish, a.baseline_finish))} d`} />
            </dl>
          )}
        </Section>

        <Section title="Durations and float">
          <dl>
            <Field label="Original duration" value={formatDurationLong(a.original_duration_hours, hoursPerDay)} />
            <Field label="Remaining duration" value={formatDurationLong(a.remaining_duration_hours, hoursPerDay)} />
            <Field label="Actual duration" value={formatDurationLong(a.actual_duration_hours, hoursPerDay)} />
            {props.hasBaseline && (
              <Field label="Baseline duration" value={formatDurationLong(a.baseline_duration_hours, hoursPerDay)} />
            )}
            <Field label="Total float" value={formatDurationLong(a.total_float_hours, hoursPerDay)} />
            <Field label="Free float" value={formatDurationLong(a.free_float_hours, hoursPerDay)} />
          </dl>
        </Section>

        <Section title="Progress">
          <dl>
            <Field label="% complete" value={formatPercent(a.percent_complete)} />
            <Field label="% complete type" value={humanize(a.percent_complete_type)} />
            <Field label="Physical % complete" value={formatPercent(a.physical_percent_complete)} />
          </dl>
        </Section>

        <Section title={`Predecessors (${predecessors.length})`}>{relList(predecessors, 'predecessor')}</Section>
        <Section title={`Successors (${successors.length})`}>{relList(successors, 'successor')}</Section>
      </div>
    </aside>
  )
}

function ChangeSection({ heading, change, ids }: { heading: string; change: ActivityChange; ids: IdDisplay }) {
  const entries = Object.entries(change.changes)
  return (
    <Section title={heading}>
      <div className="mb-2">
        <WhyBadge change={change} />
      </div>
      <dl data-testid="panel-changes">
        {entries.map(([field, c]) => (
          <div key={field} className="py-0.5 text-sm">
            <dt className="text-slate-500">{fieldLabel(field)}</dt>
            <dd className="font-medium text-slate-800 tabular-nums">{formatFieldChange(c)}</dd>
          </div>
        ))}
      </dl>
      {change.input_fields_changed && change.input_fields_changed.length > 0 && (
        <p className="mt-2 text-sm">
          <span className="text-slate-500">Edited by the planner: </span>
          <span className="font-medium">{change.input_fields_changed.map(fieldLabel).join(', ')}</span>
        </p>
      )}
      <div className="mt-2 text-sm" data-testid="panel-upstream">
        <span className="text-slate-500">Edited or added activities upstream: </span>
        {change.upstream_input_changes && change.upstream_input_changes.length > 0 ? (
          <span className="font-medium">{ids.list(change.upstream_input_changes)}</span>
        ) : (
          <span className="text-slate-400">none</span>
        )}
      </div>
    </Section>
  )
}
