// Shared state for the schedule tabs (Gantt, Changes, Variance): the list of imports,
// the selected import and everything loaded for it.
import { useCallback, useEffect, useMemo, useState } from 'react'
import type {
  Activity,
  Calendar,
  CompareResult,
  ImportDetail,
  Project,
  ProjectVersion,
  Relationship,
  WbsNode,
} from '../types/api'
import {
  compareVersion,
  getActivities,
  getCalendars,
  getImport,
  getRelationships,
  getWbs,
  listImports,
  listProjects,
} from '../api/client'
import { toGantt } from './toGantt'
import { idDisplayForSchedule, type IdDisplay } from './displayId'

export interface ScheduleData {
  id: string
  detail: ImportDetail
  activities: Activity[]
  wbs: WbsNode[]
  relationships: Relationship[]
  calendars: Calendar[]
}

/** Where an import sits: a version of a project. */
export interface Placement {
  project: Project
  version: ProjectVersion
  previous: ProjectVersion | null
}

/** Comparison of the selected version with the one before it. */
export type CompareState =
  | { status: 'none'; reason: 'standalone' | 'first-version' }
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; result: CompareResult }

export interface Lookups {
  activityById: Map<number, Activity>
  /** By activity_id as shown to users (compare results use it). */
  activityByCode: Map<string, Activity>
  calendarById: Map<number, Calendar>
  wbsById: Map<number, WbsNode>
  /** Project default calendar's hours per day; null if unknown. */
  hoursPerDay: number | null
  /** MS Project files matched by Unique ID show row numbers (task_id) as IDs. */
  rowNumbers: boolean
  /** ID text from the schedule's own activities. Pages with a compare result extend it. */
  ids: IdDisplay
}

const newestFirst = (a: ImportDetail, b: ImportDetail) => b.uploaded_at.localeCompare(a.uploaded_at)

export const errorText = (err: unknown) => (err instanceof Error ? err.message : String(err))

function flattenWbs(nodes: WbsNode[], out = new Map<number, WbsNode>()): Map<number, WbsNode> {
  for (const n of nodes) {
    if (n.unique_id != null) out.set(n.unique_id, n)
    flattenWbs(n.children ?? [], out)
  }
  return out
}

export function useWorkspace() {
  const [imports, setImports] = useState<ImportDetail[]>([])
  const [listError, setListError] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [data, setData] = useState<ScheduleData | null>(null)
  const [loadError, setLoadError] = useState<{ id: string; message: string } | null>(null)
  const [projects, setProjects] = useState<Project[]>([])
  const [compare, setCompare] = useState<{ key: string; result?: CompareResult; error?: string } | null>(null)

  const refreshProjects = useCallback(async () => {
    try {
      setProjects(await listProjects())
    } catch (err) {
      setListError(`Could not load projects: ${errorText(err)}`)
    }
  }, [])

  useEffect(() => {
    const ctrl = new AbortController()
    listProjects(ctrl.signal)
      .then(setProjects)
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) setListError(`Could not load projects: ${errorText(err)}`)
      })
    return () => ctrl.abort()
  }, [])

  // Previous imports; the newest is selected when nothing is.
  useEffect(() => {
    const ctrl = new AbortController()
    listImports(ctrl.signal)
      .then((list) => {
        const sorted = [...list].sort(newestFirst)
        setImports(sorted)
        setSelectedId((current) => current ?? sorted[0]?.id ?? null)
      })
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) setListError(`Could not load previous imports: ${errorText(err)}`)
      })
    return () => ctrl.abort()
  }, [])

  // Load everything for the selected import.
  useEffect(() => {
    if (!selectedId) return
    const ctrl = new AbortController()
    const s = ctrl.signal
    Promise.all([
      getImport(selectedId, s),
      getActivities(selectedId, s),
      getWbs(selectedId, s),
      getRelationships(selectedId, s),
      getCalendars(selectedId, s),
    ])
      .then(([detail, activities, wbs, relationships, calendars]) => {
        setData({ id: selectedId, detail, activities, wbs, relationships, calendars })
      })
      .catch((err: unknown) => {
        if (!s.aborted) setLoadError({ id: selectedId, message: errorText(err) })
      })
    return () => ctrl.abort()
  }, [selectedId])

  const selectImport = useCallback((id: string) => {
    setSelectedId(id)
    setLoadError(null)
  }, [])

  /** Adds a freshly uploaded import to the list and selects it. */
  const addImport = useCallback(
    (detail: ImportDetail) => {
      setImports((list) => [detail, ...list.filter((i) => i.id !== detail.id)].sort(newestFirst))
      selectImport(detail.id)
    },
    [selectImport],
  )

  /** import id → its project and version. */
  const placements = useMemo(() => {
    const map = new Map<string, Placement>()
    for (const project of projects) {
      const versions = [...project.versions].sort((a, b) => a.number - b.number)
      versions.forEach((version, i) => {
        map.set(version.import_id, { project, version, previous: i > 0 ? versions[i - 1] : null })
      })
    }
    return map
  }, [projects])

  const placement = selectedId ? (placements.get(selectedId) ?? null) : null
  const compareKey =
    placement && placement.version.number > 1 ? `${placement.project.id}:${placement.version.number}` : null

  // Load the comparison with the previous version (shared by the Gantt and Changes tabs).
  useEffect(() => {
    if (!compareKey || !placement) return
    const ctrl = new AbortController()
    compareVersion(placement.project.id, placement.version.number, ctrl.signal)
      .then((result) => setCompare({ key: compareKey, result }))
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) setCompare({ key: compareKey, error: errorText(err) })
      })
    return () => ctrl.abort()
    // placement is derived from compareKey's parts; compareKey alone decides when to reload.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [compareKey])

  let compareState: CompareState
  if (!placement) compareState = { status: 'none', reason: 'standalone' }
  else if (!compareKey) compareState = { status: 'none', reason: 'first-version' }
  else if (compare?.key !== compareKey) compareState = { status: 'loading' }
  else if (compare.result) compareState = { status: 'ready', result: compare.result }
  else compareState = { status: 'error', message: compare.error ?? 'Unknown error' }

  const current = data && data.id === selectedId ? data : null
  const loading = selectedId != null && current == null && loadError?.id !== selectedId

  const lookups = useMemo<Lookups | null>(() => {
    if (!current) return null
    const activityById = new Map<number, Activity>()
    const activityByCode = new Map<string, Activity>()
    for (const a of current.activities) {
      if (a.unique_id != null) activityById.set(a.unique_id, a)
      if (a.activity_id != null) activityByCode.set(a.activity_id, a)
    }
    const rowNumbers = current.detail.project.activity_id_source === 'unique_id'
    const calendarById = new Map<number, Calendar>()
    for (const c of current.calendars) if (c.unique_id != null) calendarById.set(c.unique_id, c)
    // Durations use the project default calendar.
    const defaultCalendar =
      current.calendars.find((c) => c.is_project_default) ??
      (current.detail.project.default_calendar_id != null
        ? calendarById.get(current.detail.project.default_calendar_id)
        : undefined)
    return {
      activityById,
      activityByCode,
      calendarById,
      wbsById: flattenWbs(current.wbs),
      hoursPerDay: defaultCalendar?.hours_per_day ?? null,
      rowNumbers,
      ids: idDisplayForSchedule(rowNumbers, current.activities),
    }
  }, [current])

  // Notes about data that cannot be drawn (independent of any filter).
  const problems = useMemo(
    () =>
      current && lookups
        ? toGantt(current, { criticalOnly: false, search: '' }, new Map(), null, lookups.ids).problems
        : [],
    [current, lookups],
  )

  return {
    imports,
    listError,
    selectedId,
    selectImport,
    addImport,
    current,
    loading,
    loadError: loadError && loadError.id === selectedId ? loadError.message : null,
    lookups,
    problems,
    projects,
    refreshProjects,
    placements,
    placement,
    compare: compareState,
  }
}

export type Workspace = ReturnType<typeof useWorkspace>
