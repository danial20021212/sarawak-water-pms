// Formatting helpers. API dates have no timezone ("2010-06-27T08:00:00") and are shown
// exactly as given: they are only ever split into their parts, never converted.

export const DASH = '–'

// Moments in time (upload, approval and chat times) are shown in Malaysia time. Schedule dates are
// not moments: they have no timezone and are never converted (see formatDateTime).
const KL_TIME = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kuala_Lumpur',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})
const INSTANT_RE = /^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?)(\.\d+)?(Z|[+-]\d{2}:?\d{2})$/

/**
 * A timestamp with a UTC offset ("2026-12-14T08:01:02.123456Z") in Asia/Kuala_Lumpur:
 * "2026-12-14 16:01 MYT". A value without an offset can't be placed in time and is shown as given.
 */
export function formatInstant(value: string | null | undefined): string {
  if (value == null) return DASH
  const m = INSTANT_RE.exec(value)
  if (!m) return formatDateTime(value)
  // At most milliseconds, which every browser parses.
  const d = new Date(`${m[1].replace(' ', 'T')}${(m[2] ?? '').slice(0, 4)}${m[3]}`)
  if (Number.isNaN(d.getTime())) return value
  const p: Record<string, string> = {}
  for (const part of KL_TIME.formatToParts(d)) p[part.type] = part.value
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute} MYT`
}

const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?/

interface DateParts {
  y: number
  m: number
  d: number
  h: number
  mi: number
  s: number
}

function parts(value: string): DateParts | null {
  const m = DATE_RE.exec(value)
  if (!m) return null
  return {
    y: Number(m[1]),
    m: Number(m[2]),
    d: Number(m[3]),
    h: Number(m[4] ?? 0),
    mi: Number(m[5] ?? 0),
    s: Number(m[6] ?? 0),
  }
}

/** "2010-06-27T08:00:00" → "2010-06-27 08:00". Null → "–". */
export function formatDateTime(value: string | null | undefined): string {
  if (value == null) return DASH
  const m = DATE_RE.exec(value)
  if (!m) return value
  return m[4] ? `${m[1]}-${m[2]}-${m[3]} ${m[4]}:${m[5]}` : `${m[1]}-${m[2]}-${m[3]}`
}

/** "2010-06-27T08:00:00" → "2010-06-27". Null → "–". */
export function formatDate(value: string | null | undefined): string {
  if (value == null) return DASH
  const m = DATE_RE.exec(value)
  return m ? `${m[1]}-${m[2]}-${m[3]}` : value
}

/**
 * Builds a local Date with the same wall-clock values, for drawing bars.
 * No timezone is applied, so 08:00 stays 08:00.
 */
export function toLocalDate(value: string | null | undefined): Date | null {
  if (value == null) return null
  const p = parts(value)
  if (!p) return null
  return new Date(p.y, p.m - 1, p.d, p.h, p.mi, p.s)
}

/** Wall-clock value as a plain number of days, only for differences between two API dates. */
function dayNumber(value: string): number | null {
  const p = parts(value)
  if (!p) return null
  // Date.UTC is used as a calendar calculator here (no DST gaps), not to convert anything.
  return Date.UTC(p.y, p.m - 1, p.d, p.h, p.mi, p.s) / 86_400_000
}

/** Calendar days between two API dates (a − b). Null if either is missing. */
export function daysBetween(a: string | null | undefined, b: string | null | undefined): number | null {
  if (a == null || b == null) return null
  const x = dayNumber(a)
  const y = dayNumber(b)
  return x == null || y == null ? null : x - y
}

/** Rounds to at most `decimals` places and drops trailing zeros. Null → "–". */
export function formatNumber(value: number | null | undefined, decimals = 1): string {
  if (value == null || Number.isNaN(value)) return DASH
  const f = 10 ** decimals
  const rounded = Math.round(value * f) / f
  return String(Object.is(rounded, -0) ? 0 : rounded)
}

/** Signed number, e.g. "+3", "-2.5", "0". */
export function formatSigned(value: number | null | undefined, decimals = 1): string {
  if (value == null) return DASH
  const text = formatNumber(value, decimals)
  return value > 0 && text !== '0' ? `+${text}` : text
}

/** Converts hours to days with the calendar's hours per day. Null hours stay null. */
export function hoursToDays(hours: number | null | undefined, hoursPerDay: number | null): number | null {
  if (hours == null) return null
  return hoursPerDay ? hours / hoursPerDay : hours
}

/** "5 d" (or "40 h" if hours per day is unknown). Null → "–". */
export function formatDuration(hours: number | null | undefined, hoursPerDay: number | null): string {
  if (hours == null) return DASH
  return hoursPerDay ? `${formatNumber(hours / hoursPerDay)} d` : `${formatNumber(hours)} h`
}

/** "5 d (40 h)" for the details panel. */
export function formatDurationLong(hours: number | null | undefined, hoursPerDay: number | null): string {
  if (hours == null) return DASH
  return hoursPerDay
    ? `${formatNumber(hours / hoursPerDay)} d (${formatNumber(hours)} h)`
    : `${formatNumber(hours)} h`
}

/**
 * Lag in its original unit, plus its length in days (or hours) when that differs.
 * Negative lags stay negative. E.g. "-16 hours (-2 d)", "50 percent", "0".
 */
export function formatLag(
  lag: number | null | undefined,
  lagUnit: string | null | undefined,
  lagHours: number | null | undefined,
  hoursPerDay: number | null,
): string {
  if (lag == null) return DASH
  if (lag === 0) return '0'
  const unit = lagUnit ? ` ${lagUnit.toLowerCase()}` : ''
  const main = `${formatNumber(lag, 2)}${unit}`
  if (lagHours == null) return main
  const converted = hoursPerDay
    ? `${formatNumber(lagHours / hoursPerDay, 2)} d`
    : `${formatNumber(lagHours, 2)} h`
  const isSame =
    (hoursPerDay && lagUnit?.toUpperCase().startsWith('DAY')) ||
    (!hoursPerDay && lagUnit?.toUpperCase().startsWith('HOUR'))
  return isSame ? main : `${main} (${converted})`
}

export function formatPercent(value: number | null | undefined): string {
  return value == null ? DASH : `${formatNumber(value)}%`
}

/** "NOT_STARTED" → "Not started". */
export function humanize(value: string | null | undefined): string {
  if (value == null || value === '') return DASH
  const text = value.replace(/_/g, ' ').toLowerCase()
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export function text(value: string | number | null | undefined): string {
  return value == null || value === '' ? DASH : String(value)
}
