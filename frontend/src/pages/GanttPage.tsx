import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { activityTaskId, toGantt, type GanttCompare, type GanttFilter } from '../lib/toGantt'
import type { CompareState, Lookups, ScheduleData } from '../lib/useWorkspace'
import GanttToolbar from '../components/GanttToolbar'
import ScheduleGantt, { type Zoom } from '../components/ScheduleGantt'
import ActivityPanel from '../components/ActivityPanel'

interface Props {
  data: ScheduleData
  lookups: Lookups
  /** Comparison with the previous version, for "Show changes vs previous version". */
  compare: CompareState
}

/** Gantt view of one loaded import. Mount it with key={data.id} so its state resets per import. */
export default function GanttPage({ data, lookups, compare }: Props) {
  const [compareOn, setCompareOn] = useState(false)
  const [zoom, setZoom] = useState<Zoom>('week')
  const [criticalOnly, setCriticalOnly] = useState(false)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [selectedActivity, setSelectedActivity] = useState<number | null>(null)

  // Open / closed WBS rows chosen by the user. Kept in a ref: SVAR already shows the change,
  // we only need it when the task list is rebuilt (filter, zoom, expand / collapse all).
  const openState = useRef(new Map<string, boolean>())
  const [openVersion, setOpenVersion] = useState(0)

  // Search is applied after a short pause in typing.
  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput), 200)
    return () => clearTimeout(t)
  }, [searchInput])

  const hasBaseline = data.detail.summary.has_baseline
  const filter = useMemo<GanttFilter>(() => ({ criticalOnly, search }), [criticalOnly, search])

  const compareResult = compare.status === 'ready' ? compare.result : null
  const compareData = useMemo<GanttCompare | null>(() => {
    if (!compareOn || !compareResult) return null
    return {
      changeByCode: new Map(compareResult.changed_activities.map((c) => [c.activity_id, c])),
      addedCodes: new Set(
        compareResult.added_activities.flatMap((a) => (a.activity_id != null ? [a.activity_id] : [])),
      ),
    }
  }, [compareOn, compareResult])

  const gantt = useMemo(
    () => {
      // openVersion is a dependency so "expand / collapse all" rebuilds the list.
      void openVersion
      // eslint-disable-next-line react-hooks/refs -- read on purpose, see openState above
      return toGantt(data, filter, openState.current, compareData, lookups.ids)
    },
    [data, filter, openVersion, compareData, lookups.ids],
  )

  const setAllOpen = (open: boolean) => {
    for (const id of gantt.wbsIds) openState.current.set(id, open)
    setOpenVersion((v) => v + 1)
  }

  const handleSelectTask = useCallback((taskId: string) => {
    const m = /^act-(\d+)$/.exec(taskId)
    if (m) setSelectedActivity(Number(m[1]))
  }, [])

  const handleToggle = useCallback((taskId: string, open: boolean) => {
    openState.current.set(taskId, open)
  }, [])

  const activity = selectedActivity != null ? lookups.activityById.get(selectedActivity) : undefined

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-b border-slate-200 bg-slate-50 px-4 py-2">
        <GanttToolbar
          zoom={zoom}
          onZoom={setZoom}
          onExpandAll={() => setAllOpen(true)}
          onCollapseAll={() => setAllOpen(false)}
          criticalOnly={criticalOnly}
          onCriticalOnly={setCriticalOnly}
          search={searchInput}
          onSearch={setSearchInput}
          idHeader={lookups.ids.header}
          shown={gantt.shown}
          compare={
            compare.status === 'none'
              ? null
              : {
                  on: compareOn,
                  onChange: setCompareOn,
                  note:
                    compare.status === 'loading'
                      ? 'loading…'
                      : compare.status === 'error'
                        ? `not available: ${compare.message}`
                        : null,
                }
          }
        />
      </div>

      <div className="flex min-h-0 flex-1">
        <div className="relative min-w-0 flex-1">
          {gantt.tasks.length === 0 ? (
            <div className="p-6 text-sm text-slate-500">No activities match the current filter.</div>
          ) : (
            <ScheduleGantt
              tasks={gantt.tasks}
              links={gantt.links}
              relationshipByLinkId={gantt.relationshipByLinkId}
              activityById={lookups.activityById}
              hoursPerDay={lookups.hoursPerDay}
              hasBaseline={hasBaseline}
              ids={lookups.ids}
              compareOn={compareData != null}
              zoom={zoom}
              selectedId={selectedActivity != null ? activityTaskId(selectedActivity) : null}
              onSelect={handleSelectTask}
              onToggle={handleToggle}
            />
          )}
        </div>
        {activity && (
          <ActivityPanel
            activity={activity}
            relationships={data.relationships}
            activityById={lookups.activityById}
            wbsById={lookups.wbsById}
            calendarById={lookups.calendarById}
            hoursPerDay={lookups.hoursPerDay}
            hasBaseline={hasBaseline}
            onSelectActivity={setSelectedActivity}
            onClose={() => setSelectedActivity(null)}
            ids={lookups.ids}
          />
        )}
      </div>
    </div>
  )
}
