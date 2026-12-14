// Maps the API's WBS tree, activities and relationships to SVAR Gantt tasks and links.
import type { ILink, ITask, TLinkType } from '@svar-ui/react-gantt'
import type { Activity, ActivityChange, Relationship, WbsNode } from '../types/api'
import { toLocalDate } from './format'
import { idDisplayForSchedule, type IdDisplay } from './displayId'

export interface WbsMeta {
  kind: 'wbs'
  wbs: WbsNode
  /** Earliest start / latest finish of the activities under the node (API strings). */
  start: string | null
  finish: string | null
  /** True when nothing under the node has dates, so no bar is drawn. */
  empty: boolean
}

export interface ActivityMeta {
  kind: 'activity'
  activity: Activity
  /** The ID shown for it: activity_id, or the row number for MS Project files (see displayId.ts). */
  displayId: string
  /** Set only in compare mode: the activity's changes vs the previous version (null = unchanged). */
  compare?: { change: ActivityChange | null; isNew: boolean }
}

/** Compare-mode data, keyed by activity_id. */
export interface GanttCompare {
  changeByCode: Map<string, ActivityChange>
  addedCodes: Set<string>
}

export type RowMeta = WbsMeta | ActivityMeta

/** A SVAR task with our own data attached under `meta`. */
export interface GanttTask extends ITask {
  id: string
  text: string
  meta: RowMeta
}

export interface GanttLink extends ILink {
  id: string
  source: string
  target: string
}

export const wbsTaskId = (id: number | null | undefined) => `wbs-${id ?? 'none'}`
export const activityTaskId = (id: number | null | undefined) => `act-${id ?? 'none'}`

const LINK_TYPES: Record<string, TLinkType> = {
  FS: 'e2s',
  SS: 's2s',
  FF: 'e2e',
  SF: 's2e',
}

/** Reads our row data back from a SVAR task or grid row. */
export function metaOf(row: { [key: string]: unknown } | null | undefined): RowMeta | null {
  const meta = row?.meta
  if (typeof meta === 'object' && meta !== null && 'kind' in meta) return meta as RowMeta
  return null
}

export interface GanttFilter {
  criticalOnly: boolean
  search: string
}

export interface GanttInput {
  wbs: WbsNode[]
  activities: Activity[]
  relationships: Relationship[]
}

export interface GanttOutput {
  tasks: GanttTask[]
  links: GanttLink[]
  /** Link id → relationship, for tooltips. */
  relationshipByLinkId: Map<string, Relationship>
  /** Every WBS task id, for expand / collapse all. */
  wbsIds: string[]
  /** What is drawn right now (after filters). */
  shown: { activities: number; milestones: number; critical: number; wbs: number; links: number }
  /** Data that cannot be drawn, independent of filters. */
  problems: string[]
}

/** Search finds the displayed ID, the activity_id and the name. */
function matches(a: Activity, filter: GanttFilter, ids: IdDisplay): boolean {
  if (filter.criticalOnly && !a.critical) return false
  const q = filter.search.trim().toLowerCase()
  if (!q) return true
  return ids.matches(a, q) || (a.name ?? '').toLowerCase().includes(q)
}

const PLAIN_IDS = idDisplayForSchedule(false, [])

const earlier = (a: string | null, b: string | null) => (a == null ? b : b == null ? a : a <= b ? a : b)
const later = (a: string | null, b: string | null) => (a == null ? b : b == null ? a : a >= b ? a : b)

/**
 * Builds the task list in tree order (parents before children).
 * `open` holds the expanded state the user chose; WBS rows default to open.
 * When a filter is active, WBS rows with no matching activity are left out and
 * the rest are opened so the matches are visible.
 */
export function toGantt(
  input: GanttInput,
  filter: GanttFilter,
  open: ReadonlyMap<string, boolean>,
  compare?: GanttCompare | null,
  ids: IdDisplay = PLAIN_IDS,
): GanttOutput {
  const problems: string[] = []
  const filtering = filter.criticalOnly || filter.search.trim() !== ''

  // Index WBS nodes so activities pointing at unknown nodes can be detected.
  const wbsIdSet = new Set<number>()
  const walkIds = (nodes: WbsNode[]) =>
    nodes.forEach((n) => {
      if (n.unique_id != null) wbsIdSet.add(n.unique_id)
      walkIds(n.children ?? [])
    })
  walkIds(input.wbs)

  // Activities that can be drawn, grouped by parent WBS (null = top level).
  const byWbs = new Map<number | null, Activity[]>()
  const undated: string[] = []
  let orphans = 0
  for (const a of input.activities) {
    if (toLocalDate(a.start) == null || toLocalDate(a.finish ?? a.start) == null) {
      undated.push(a.activity_id != null || a.task_id != null ? ids.row(a) : String(a.unique_id ?? '?'))
      continue
    }
    let parent = a.wbs_id ?? null
    if (parent != null && !wbsIdSet.has(parent)) {
      orphans++
      parent = null
    }
    const list = byWbs.get(parent)
    if (list) list.push(a)
    else byWbs.set(parent, [a])
  }
  if (undated.length) {
    problems.push(
      `${undated.length} activit${undated.length === 1 ? 'y has' : 'ies have'} no start/finish date and ` +
        `${undated.length === 1 ? 'is' : 'are'} not drawn: ${undated.slice(0, 10).join(', ')}` +
        (undated.length > 10 ? ', …' : ''),
    )
  }
  if (orphans) {
    problems.push(
      `${orphans} activit${orphans === 1 ? 'y points' : 'ies point'} to a WBS node that does not exist; shown at the top level.`,
    )
  }

  const tasks: GanttTask[] = []
  const wbsIds: string[] = []
  const shownActivityIds = new Set<number>()
  const shown = { activities: 0, milestones: 0, critical: 0, wbs: 0, links: 0 }

  const activityTask = (a: Activity, parent: string | null): GanttTask => {
    const start = toLocalDate(a.start) as Date
    const finish = toLocalDate(a.finish ?? a.start) as Date
    shown.activities++
    if (a.is_milestone) shown.milestones++
    if (a.critical) shown.critical++
    if (a.unique_id != null) shownActivityIds.add(a.unique_id)
    const pct = a.percent_complete
    return {
      id: activityTaskId(a.unique_id),
      ...(parent ? { parent } : {}),
      text: a.name ?? a.activity_id ?? '',
      type: a.is_milestone ? 'milestone' : 'task',
      start,
      // A milestone is a point in time; finished-before-started data is clamped.
      end: a.is_milestone || finish < start ? start : finish,
      progress: pct != null && pct >= 0 && pct <= 100 ? pct : 0,
      meta: {
        kind: 'activity',
        activity: a,
        displayId: ids.row(a),
        ...(compare && {
          compare: {
            change: (a.activity_id != null ? compare.changeByCode.get(a.activity_id) : undefined) ?? null,
            isNew: a.activity_id != null && compare.addedCodes.has(a.activity_id),
          },
        }),
      },
    }
  }

  /** Returns the node's tasks (itself first, then descendants) or null when filtered out. */
  const buildNode = (node: WbsNode, parent: string | null): GanttTask[] | null => {
    const id = wbsTaskId(node.unique_id)
    const own = (byWbs.get(node.unique_id ?? null) ?? []).filter((a) => matches(a, filter, ids))
    const ownTasks = own.map((a) => activityTask(a, id))
    const childTasks: GanttTask[] = []
    for (const child of node.children ?? []) {
      const built = buildNode(child, id)
      if (built) childTasks.push(...built)
    }
    if (filtering && ownTasks.length === 0 && childTasks.length === 0) return null

    // The summary row spans everything under it.
    let start: string | null = null
    let finish: string | null = null
    for (const t of [...ownTasks, ...childTasks]) {
      const m = t.meta
      if (m.kind === 'activity') {
        start = earlier(start, m.activity.start ?? null)
        finish = later(finish, m.activity.finish ?? m.activity.start ?? null)
      }
    }
    const startDate = toLocalDate(start)
    const finishDate = toLocalDate(finish)
    wbsIds.push(id)
    shown.wbs++
    const summary: GanttTask = {
      id,
      ...(parent ? { parent } : {}),
      text: node.name ?? node.code ?? '',
      type: 'summary',
      // SVAR cannot draw a summary without dates; an empty node gets a hidden placeholder bar.
      start: startDate ?? undefined,
      end: finishDate ?? undefined,
      open: filtering ? true : (open.get(id) ?? true),
      meta: { kind: 'wbs', wbs: node, start, finish, empty: startDate == null },
    }
    return [summary, ...ownTasks, ...childTasks]
  }

  // Top-level activities (no WBS) first, then the WBS tree.
  for (const a of byWbs.get(null) ?? []) if (matches(a, filter, ids)) tasks.push(activityTask(a, null))
  for (const root of input.wbs) {
    const built = buildNode(root, null)
    if (built) tasks.push(...built)
  }

  // Empty WBS nodes need some date: use the earliest date in the chart, the bar is hidden.
  const anyDate = tasks.reduce<Date | null>(
    (min, t) => (t.start && (!min || t.start < min) ? t.start : min),
    null,
  )
  for (const t of tasks) {
    if (t.meta.kind === 'wbs' && t.meta.empty) {
      const d = anyDate ?? new Date()
      t.start = d
      t.end = d
    }
  }

  // Links between activities that are drawn.
  const links: GanttLink[] = []
  const relationshipByLinkId = new Map<string, Relationship>()
  let unknownType = 0
  let missingEnds = 0
  input.relationships.forEach((r, i) => {
    const type = LINK_TYPES[r.type.toUpperCase()]
    if (!type) {
      unknownType++
      return
    }
    if (r.predecessor_id == null || r.successor_id == null) {
      missingEnds++
      return
    }
    if (!shownActivityIds.has(r.predecessor_id) || !shownActivityIds.has(r.successor_id)) {
      // Hidden by a filter is expected; otherwise the activity is unknown or has no dates.
      if (!filtering) missingEnds++
      return
    }
    const id = r.unique_id != null ? `rel-${r.unique_id}` : `rel-idx-${i}`
    links.push({
      id,
      type,
      source: activityTaskId(r.predecessor_id),
      target: activityTaskId(r.successor_id),
    })
    relationshipByLinkId.set(id, r)
  })
  shown.links = links.length
  if (unknownType) problems.push(`${unknownType} relationship(s) with an unknown type are not drawn.`)
  if (missingEnds) {
    problems.push(
      `${missingEnds} relationship(s) are not drawn because their predecessor or successor is missing or has no dates.`,
    )
  }

  return { tasks, links, relationshipByLinkId, wbsIds, shown, problems }
}
