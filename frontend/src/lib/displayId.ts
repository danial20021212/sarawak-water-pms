import type { Activity } from '../types/api'
import { text } from './format'

/** Anything that carries an activity_id and, from MS Project files, a task_id (row number). */
export interface IdRow {
  activity_id?: string | null
  task_id?: number | null
}

/**
 * How activity IDs are shown.
 *
 * MS Project files without P6 activity IDs (project.activity_id_source === 'unique_id') match
 * activities by Unique ID, which users never see. Those files show the task_id (MS Project's row
 * number) under the header "ID". Matching and lookups keep using activity_id; only the text
 * changes. P6 files show activity_id under "Activity ID", as before.
 */
export interface IdDisplay {
  rowNumbers: boolean
  header: 'ID' | 'Activity ID'
  /** A row that carries its own task_id (activities, compare and variance rows). */
  row(r: IdRow): string
  /** A bare activity_id (summary lists, upstream lists, relationships). */
  code(activityId: string | null | undefined): string
  /** Several bare activity_ids, joined with ", ". */
  list(activityIds: string[]): string
  /** For search boxes: matches the displayed ID and the activity_id. */
  matches(r: IdRow, query: string): boolean
}

/**
 * task_id by activity_id. Later lists win, so pass the schedule's activities first and the
 * compare result's rows after it. Values are the backend's task_id, never derived.
 */
function taskIdMap(lists: Iterable<IdRow>[]): Map<string, number> {
  const map = new Map<string, number>()
  for (const list of lists) {
    for (const r of list) if (r.activity_id != null && r.task_id != null) map.set(r.activity_id, r.task_id)
  }
  return map
}

function makeIdDisplay(rowNumbers: boolean, taskIds: Map<string, number>): IdDisplay {
  const code = (id: string | null | undefined): string => {
    if (!rowNumbers || id == null) return text(id)
    const t = taskIds.get(id)
    // No row number known for this activity (e.g. a removed one that the result doesn't list).
    return t != null ? String(t) : `UID ${id}`
  }
  const row = (r: IdRow): string => (rowNumbers && r.task_id != null ? String(r.task_id) : code(r.activity_id))
  return {
    rowNumbers,
    header: rowNumbers ? 'ID' : 'Activity ID',
    row,
    code,
    list: (ids) => ids.map(code).join(', '),
    matches: (r, query) => {
      const q = query.trim().toLowerCase()
      if (!q) return true
      return (r.activity_id ?? '').toLowerCase().includes(q) || row(r).toLowerCase().includes(q)
    },
  }
}

/** From the loaded schedule only. */
export function idDisplayForSchedule(rowNumbers: boolean, activities: Activity[]): IdDisplay {
  return makeIdDisplay(rowNumbers, taskIdMap([activities]))
}

/** The schedule's row numbers, overridden by those a compare or variance result gives. */
export function idDisplayWithRows(rowNumbers: boolean, activities: Activity[], ...rows: IdRow[][]): IdDisplay {
  return makeIdDisplay(rowNumbers, taskIdMap([activities, ...rows]))
}
