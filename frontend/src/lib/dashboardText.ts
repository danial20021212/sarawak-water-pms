// Wording and colours for the Dashboard tab. Formatting only: signs, plurals and the colour
// chosen from schedule_status. No value is worked out here.
import type { DashboardReference, ScheduleStatus } from '../types/api'
import { DASH, formatSigned } from './format'

// ---------------------------------------------------------------- wording helpers (formatting only)

/** "1 day", "14 days". */
export const days = (n: number) => `${n} ${Math.abs(n) === 1 ? 'day' : 'days'}`

/** A change in calendar days: "+14 days", "-3 days", "No change"; null → "–". */
export function changeDays(n: number | null | undefined): string {
  if (n == null) return DASH
  if (n === 0) return 'No change'
  return `${formatSigned(n, 0)} ${Math.abs(n) === 1 ? 'day' : 'days'}`
}

/** "(12 days ago)", "(today)"; empty when unknown. */
export function ageText(n: number | null | undefined): string {
  if (n == null) return ''
  if (n === 0) return '(today)'
  return n > 0 ? `(${days(n)} ago)` : `(in ${days(-n)})`
}

/** How the reference is named in sentences: "the baseline" or "version 1"; null without one. */
export function referenceLabel(ref: DashboardReference): string | null {
  if (ref.type === 'baseline') return 'the baseline'
  if (ref.type === 'previous_version') return ref.version != null ? `version ${ref.version}` : 'the previous version'
  return null
}

// ---------------------------------------------------------------- status

export const STATUS: Record<ScheduleStatus, { label: string; pill: string; bar: string; value: string }> = {
  on_track: { label: 'On track', pill: 'bg-green-100 text-green-800 ring-green-300', bar: 'border-l-green-500', value: 'text-green-700' },
  delayed: { label: 'Delayed', pill: 'bg-amber-100 text-amber-900 ring-amber-300', bar: 'border-l-amber-500', value: 'text-amber-700' },
  critical: { label: 'Critical', pill: 'bg-red-100 text-red-800 ring-red-300', bar: 'border-l-red-600', value: 'text-red-700' },
  not_assessed: { label: 'Not assessed', pill: 'bg-slate-100 text-slate-700 ring-slate-300', bar: 'border-l-slate-400', value: 'text-slate-900' },
}

export const statusValueColor = (s: ScheduleStatus) => STATUS[s].value
export const statusBarColor = (s: ScheduleStatus) => STATUS[s].bar

