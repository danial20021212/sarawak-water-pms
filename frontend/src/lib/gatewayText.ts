// Wording and formatting for the AI screens. Formatting only: every status, statement, number and
// message shown comes from the AI gateway (or the schedule backend for activity names and row numbers).
import type { Activity } from '../types/api'
import type { DraftReview, DraftStatus, OfficerFlag, StatementSource } from '../types/gateway'
import { ApiError } from '../api/client'
import { GATEWAY_URL } from '../api/gateway'
import { errorText } from './useWorkspace'
import { DASH, humanize } from './format'

export const DRAFT_STATUS: Record<DraftStatus, { label: string; pill: string }> = {
  draft: { label: 'Waiting for approval', pill: 'bg-blue-100 text-blue-800 ring-blue-300' },
  blocked: { label: 'Blocked by guardrail', pill: 'bg-red-100 text-red-800 ring-red-300' },
  approved: { label: 'Approved', pill: 'bg-green-100 text-green-800 ring-green-300' },
  rejected: { label: 'Rejected', pill: 'bg-slate-200 text-slate-800 ring-slate-300' },
}

export function draftStatusInfo(status: string): { label: string; pill: string } {
  return status in DRAFT_STATUS
    ? DRAFT_STATUS[status as DraftStatus]
    : { label: humanize(status), pill: 'bg-slate-100 text-slate-700 ring-slate-300' }
}

/** Headings for the letter's sections (ai-gateway/app/review.py SECTIONS). */
const SECTION_LABELS: Record<string, string> = {
  introduction: 'Introduction',
  project_finish: 'Project finish',
  critical_duration_cuts: 'Duration cuts on the critical path',
  not_started_remaining_cuts: 'Remaining duration cuts on not-started critical activities',
  activities_added: 'Activities added',
  activities_removed: 'Activities removed',
  actual_dates_changed: 'Actual dates changed',
  negative_float: 'Negative float',
  logic_links: 'Logic links',
  became_critical: 'Became critical',
  no_longer_critical: 'No longer critical',
  closing: 'Closing',
}

export const sectionLabel = (section: string | null | undefined) =>
  section ? (SECTION_LABELS[section] ?? humanize(section)) : DASH

const TIMESTAMP_RE = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$/

/**
 * "2026-12-14T08:01:02.123Z" → "2026-12-14 08:01 UTC"; another offset is shown as written
 * ("… 16:01 +08:00"). Never converted to another timezone.
 */
export function formatTimestamp(value: string | null | undefined): string {
  if (value == null) return DASH
  const m = TIMESTAMP_RE.exec(value)
  if (!m) return value
  const zone = m[3] == null ? '' : m[3] === 'Z' || /^[+-]00:?00$/.test(m[3]) ? ' UTC' : ` ${m[3]}`
  return `${m[1]} ${m[2]}${zone}`
}

/** A gateway error as plain text; an unreachable gateway gets its own sentence. */
export function gatewayErrorText(err: unknown): string {
  if (err instanceof ApiError && err.status === 0) {
    return `The AI gateway is not running or cannot be reached (${GATEWAY_URL}). The rest of the app still works.`
  }
  return errorText(err)
}

/** "Not approved (HTTP 403): <the gateway's message>". */
export function actionErrorText(prefix: string, err: unknown): string {
  const status = err instanceof ApiError && err.status ? ` (HTTP ${err.status})` : ''
  return `${prefix}${status}: ${gatewayErrorText(err)}`
}

/** An officer flag as text: “36”: number not in the cited data. */
export function flagText(flag: OfficerFlag): string {
  return `“${flag.text}”: ${flag.reason ?? flag.kind}`
}

/** The activities of one cited version, from the schedule backend (for names and row numbers). */
export interface VersionActivities {
  /** MS Project file matched by Unique ID: show the row number as "ID". */
  rowNumbers: boolean
  byActivityId: Map<string, Activity>
}

/**
 * A source as text, e.g. "v2 · A1050", "v2 · project", or for MS Project files "v2 · ID 2 (UID 287)".
 * The title adds the activity name when the schedule backend gave it.
 */
export function sourceLabel(
  src: StatementSource,
  lookup: Map<number, VersionActivities> | null,
): { text: string; title: string } {
  if (src.activity_id == null) {
    return { text: `v${src.version} · project`, title: `Version ${src.version}, project-level data` }
  }
  const acts = lookup?.get(src.version)
  const activity = acts?.byActivityId.get(src.activity_id)
  const name = activity?.name ? `: ${activity.name}` : ''
  if (acts?.rowNumbers) {
    const id = activity?.task_id != null ? `ID ${activity.task_id} (UID ${src.activity_id})` : `UID ${src.activity_id}`
    return { text: `v${src.version} · ${id}`, title: `Version ${src.version}, ${id}${name}` }
  }
  return { text: `v${src.version} · ${src.activity_id}`, title: `Version ${src.version}, activity ${src.activity_id}${name}` }
}

/** The latest review with this action (reviews come oldest first). */
export function lastReview(reviews: DraftReview[], action: string): DraftReview | null {
  for (let i = reviews.length - 1; i >= 0; i--) if (reviews[i].action === action) return reviews[i]
  return null
}

/** "Demo Officer (officer)", or the user id when the name isn't given. */
export function reviewerText(r: DraftReview): string {
  const who = r.user_name || r.user_id
  return r.role ? `${who} (${r.role})` : who
}
