// Reading and formatting the backend's change data. Nothing here recomputes a difference:
// every number shown comes from the API response.
import type {
  ActivityChange,
  CompareSummary,
  DateChange,
  FieldChange,
  HoursChange,
  PercentChange,
  ValueChange,
} from '../types/api'
import { DASH, formatDateTime, formatNumber, formatSigned } from './format'
import type { IdDisplay } from './displayId'

type Changes = Record<string, FieldChange> | undefined

export function dateChange(changes: Changes, field: string): DateChange | null {
  const c = changes?.[field]
  return c?.kind === 'date' ? c : null
}

export function hoursChange(changes: Changes, field: string): HoursChange | null {
  const c = changes?.[field]
  return c?.kind === 'hours' ? c : null
}

export function percentChange(changes: Changes, field: string): PercentChange | null {
  const c = changes?.[field]
  return c?.kind === 'percent' ? c : null
}

export function valueChange(changes: Changes, field: string): ValueChange | null {
  const c = changes?.[field]
  return c?.kind === 'value' ? c : null
}

export type CriticalChange = 'became' | 'stopped' | 'changed'

/** From the backend's `critical` value change. */
export function criticalChange(change: ActivityChange): CriticalChange | null {
  const c = valueChange(change.changes, 'critical')
  if (!c) return null
  if (c.from === false && c.to === true) return 'became'
  if (c.from === true && c.to === false) return 'stopped'
  return 'changed'
}

/** The finish slip the backend calculated, in calendar days; null if finish did not change or is unknown. */
export function finishSlip(change: ActivityChange): number | null {
  return dateChange(change.changes, 'finish')?.difference_calendar_days ?? null
}

/** "+14 working days", or "+112 h" when working days are not given. */
export function formatHoursDifference(c: HoursChange | null): string {
  if (!c) return DASH
  if (c.difference_working_days != null) {
    const n = c.difference_working_days
    return `${formatSigned(n, 2)} working day${Math.abs(n) === 1 ? '' : 's'}`
  }
  if (c.difference_hours != null) return `${formatSigned(c.difference_hours, 2)} h`
  return DASH
}

export function formatHours(value: number | null | undefined): string {
  return value == null ? DASH : `${formatNumber(value, 2)} h`
}

export function formatCalendarDays(value: number | null | undefined): string {
  if (value == null) return DASH
  return `${formatSigned(value, 0)} calendar day${Math.abs(value) === 1 ? '' : 's'}`
}

function formatValue(v: boolean | string | null | undefined): string {
  if (v == null) return DASH
  if (typeof v === 'boolean') return v ? 'Yes' : 'No'
  return v
}

export const FIELD_LABELS: Record<string, string> = {
  start: 'Start',
  finish: 'Finish',
  original_duration: 'Original duration',
  remaining_duration: 'Remaining duration',
  total_float: 'Total float',
  critical: 'Critical',
  percent_complete: '% complete',
  status: 'Status',
  actual_start: 'Actual start',
  actual_finish: 'Actual finish',
  name: 'Name',
  wbs_code: 'WBS',
  calendar: 'Calendar',
}

export const fieldLabel = (field: string) => FIELD_LABELS[field] ?? field

/** One field change as text, e.g. "48 h → 160 h (+112 h, +14 working days)". */
export function formatFieldChange(c: FieldChange): string {
  switch (c.kind) {
    case 'date': {
      const diff = c.difference_calendar_days != null ? ` (${formatCalendarDays(c.difference_calendar_days)})` : ''
      return `${formatDateTime(c.from)} → ${formatDateTime(c.to)}${diff}`
    }
    case 'hours': {
      const parts: string[] = []
      if (c.difference_hours != null) parts.push(`${formatSigned(c.difference_hours, 2)} h`)
      if (c.difference_working_days != null) parts.push(formatHoursDifference(c))
      return `${formatHours(c.from_hours)} → ${formatHours(c.to_hours)}${parts.length ? ` (${parts.join(', ')})` : ''}`
    }
    case 'percent': {
      const fmt = (v: number | null | undefined) => (v == null ? DASH : `${formatNumber(v, 2)}%`)
      const diff = c.difference_points != null ? ` (${formatSigned(c.difference_points, 2)} points)` : ''
      return `${fmt(c.from)} → ${fmt(c.to)}${diff}`
    }
    case 'value':
      return `${formatValue(c.from)} → ${formatValue(c.to)}`
  }
}

export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** Plain sentences built only from the backend's counts. */
export function headlineSentences(s: CompareSummary, ids: IdDisplay): string[] {
  const out: string[] = []
  const f = s.project_finish
  if (f.difference_calendar_days != null && f.difference_calendar_days !== 0) {
    out.push(
      `The project finish moved from ${formatDateTime(f.from)} to ${formatDateTime(f.to)} (${formatCalendarDays(f.difference_calendar_days)}).`,
    )
  } else if (f.difference_calendar_days === 0) {
    out.push(`The project finish did not change (${formatDateTime(f.to)}).`)
  } else {
    out.push(`Project finish: ${formatDateTime(f.from)} → ${formatDateTime(f.to)}.`)
  }
  const edited = s.activities_input_changed
  const delayed = s.activities_delayed
  if (edited > 0 && delayed > 0) {
    out.push(`${plural(edited, 'activity was', 'activities were')} edited and ${delayed} ${delayed === 1 ? 'was' : 'were'} delayed as a result.`)
  } else if (edited > 0) {
    out.push(`${plural(edited, 'activity was', 'activities were')} edited; no activity finishes later than before.`)
  } else if (delayed > 0) {
    out.push(`No activity was edited by the planner, but ${plural(delayed, 'activity finishes', 'activities finish')} later than before.`)
  }
  if (s.became_critical.length || s.no_longer_critical.length) {
    const parts: string[] = []
    // Row numbers alone read as counts, so they get an "ID" / "IDs" prefix.
    const named = (list: string[]) =>
      ids.rowNumbers ? `${list.length === 1 ? 'ID' : 'IDs'} ${ids.list(list)}` : ids.list(list)
    if (s.became_critical.length) parts.push(`${named(s.became_critical)} became critical`)
    if (s.no_longer_critical.length) parts.push(`${named(s.no_longer_critical)} ${s.no_longer_critical.length === 1 ? 'is' : 'are'} no longer critical`)
    out.push(`${parts.join('; ')}.`)
  }
  return out
}

