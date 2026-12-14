import { useMemo, useState } from 'react'
import type { CompareResult } from '../types/api'
import type { CompareState, Lookups, Placement, ScheduleData } from '../lib/useWorkspace'
import { formatCalendarDays, headlineSentences } from '../lib/changes'
import { formatDate, formatDateTime } from '../lib/format'
import { idDisplayWithRows } from '../lib/displayId'
import ChangeTable from '../components/ChangeTable'
import ActivityPanel from '../components/ActivityPanel'
import {
  ActivityRefTable,
  CalendarSection,
  Card,
  NotesBox,
  RelationshipSection,
  SectionBlock,
  UnmatchedWarning,
  WbsSection,
} from '../components/CompareParts'

interface Props {
  data: ScheduleData
  lookups: Lookups
  placement: Placement | null
  compare: CompareState
}

function nothingChanged(r: CompareResult): boolean {
  const rel = r.relationships
  const cal = r.calendars
  const wbs = r.wbs
  const empty = (list: unknown[] | undefined) => !list || list.length === 0
  return (
    r.changed_activities.length === 0 &&
    r.added_activities.length === 0 &&
    r.removed_activities.length === 0 &&
    r.unmatched_activities.length === 0 &&
    empty(rel.added) && empty(rel.removed) && empty(rel.modified) && empty(rel.ambiguous) &&
    empty(cal.added) && empty(cal.removed) && empty(cal.changed) && empty(cal.ambiguous) &&
    empty(wbs.added) && empty(wbs.removed) && empty(wbs.renamed) &&
    !r.summary.data_date.difference_calendar_days
  )
}

export default function ChangesPage({ data, lookups, placement, compare }: Props) {
  const [selectedCode, setSelectedCode] = useState<string | null>(null)

  const result = compare.status === 'ready' ? compare.result : null
  const changeByCode = useMemo(
    () => new Map((result?.changed_activities ?? []).map((c) => [c.activity_id, c])),
    [result],
  )
  // Row numbers from the compare result first ("to" side for changed activities), then the schedule.
  const ids = useMemo(
    () =>
      idDisplayWithRows(
        lookups.rowNumbers,
        data.activities,
        result?.removed_activities ?? [],
        result?.added_activities ?? [],
        result?.changed_activities ?? [],
      ),
    [lookups.rowNumbers, data.activities, result],
  )
  const idList = (list: string[]) => (list.length ? ids.list(list) : 'none')

  if (compare.status === 'none') {
    return (
      <div className="p-6 text-sm text-slate-600" data-testid="changes-message">
        {compare.reason === 'first-version'
          ? `This is version 1 of “${placement?.project.name ?? 'the project'}”. There is no earlier version to compare with.`
          : 'This import is not in a project yet. Add it to a project (button next to the schedule list) to compare it with the previous version.'}
      </div>
    )
  }
  if (compare.status === 'loading') return <div className="p-6 text-sm text-slate-500">Comparing with the previous version…</div>
  if (compare.status === 'error') {
    return (
      <div className="m-4 rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
        Could not compare with the previous version: {compare.message}
      </div>
    )
  }

  const r = compare.result
  const s = r.summary
  const prev = placement?.previous
  const selectedChange = selectedCode ? changeByCode.get(selectedCode) : undefined
  const selectedActivity = selectedCode ? lookups.activityByCode.get(selectedCode) : undefined
  const unchanged = nothingChanged(r)

  return (
    <div className="flex h-full min-h-0">
      <div className="min-w-0 flex-1 space-y-5 overflow-y-auto p-4">
        <p className="text-sm text-slate-600">
          Version {placement?.version.number} ({r.to_import.filename}, data date {formatDate(r.to_import.data_date)}) compared
          with version {prev?.number ?? '?'} ({r.from_import.filename}, data date {formatDate(r.from_import.data_date)}).
        </p>

        {unchanged ? (
          <p className="rounded border border-green-200 bg-green-50 px-4 py-3 text-base text-green-900" data-testid="no-changes">
            No changes between these versions.
          </p>
        ) : (
          <>
            <div className="flex flex-wrap gap-2" data-testid="headline">
              <Card
                title="Project finish"
                value={formatCalendarDays(s.project_finish.difference_calendar_days)}
                detail={`${formatDateTime(s.project_finish.from)} → ${formatDateTime(s.project_finish.to)}`}
                tone={(s.project_finish.difference_calendar_days ?? 0) > 0 ? 'red' : undefined}
                testId="card-finish"
              />
              <Card
                title="Edited by the planner"
                value={s.activities_input_changed}
                detail={idList(s.input_changed_activity_ids)}
                tone="amber"
                testId="card-edited"
              />
              <Card
                title="Delayed (finish later than before)"
                value={s.activities_delayed}
                detail={`${s.activities_changed} changed in total, ${s.activities_recalculated_only} only recalculated`}
                tone={s.activities_delayed > 0 ? 'red' : undefined}
                testId="card-delayed"
              />
              <Card title="Became critical" value={s.became_critical.length} detail={idList(s.became_critical)} tone="red" testId="card-became" />
              <Card
                title="No longer critical"
                value={s.no_longer_critical.length}
                detail={idList(s.no_longer_critical)}
                tone="green"
                testId="card-stopped"
              />
            </div>
            <div className="space-y-1 text-sm text-slate-800" data-testid="sentences">
              {headlineSentences(s, ids).map((t, i) => (
                <p key={i}>{t}</p>
              ))}
              <p className="text-xs text-slate-500">
                Data date: {formatDateTime(s.data_date.from)} → {formatDateTime(s.data_date.to)}
                {s.data_date.difference_calendar_days ? ` (${formatCalendarDays(s.data_date.difference_calendar_days)})` : ''}.
                Added {s.activities_added}, removed {s.activities_removed}, not compared {s.activities_unmatched}. Relationships:{' '}
                {s.relationships_added} added, {s.relationships_removed} removed, {s.relationships_modified} modified,{' '}
                {s.relationships_ambiguous} ambiguous.
              </p>
            </div>
          </>
        )}

        <UnmatchedWarning items={r.unmatched_activities} ids={ids} />

        {r.changed_activities.length > 0 && (
          <SectionBlock title={`Changed activities (${r.changed_activities.length})`} testId="delay-table">
            <ChangeTable mode="compare" changes={r.changed_activities} selectedCode={selectedCode} onSelect={setSelectedCode} ids={ids} />
          </SectionBlock>
        )}

        {!unchanged && (
          <>
            <SectionBlock title={`Added activities (${r.added_activities.length})`}>
              <ActivityRefTable items={r.added_activities} empty="No activities were added." ids={ids} />
            </SectionBlock>
            <SectionBlock title={`Removed activities (${r.removed_activities.length})`}>
              <ActivityRefTable items={r.removed_activities} empty="No activities were removed." ids={ids} />
            </SectionBlock>
            <SectionBlock title="Relationships">
              <RelationshipSection diff={r.relationships} ids={ids} />
            </SectionBlock>
            <SectionBlock title="Calendars">
              <CalendarSection diff={r.calendars} />
            </SectionBlock>
            <SectionBlock title="WBS">
              <WbsSection diff={r.wbs} />
            </SectionBlock>
          </>
        )}

        <NotesBox notes={r.notes} />
      </div>

      {selectedActivity && (
        <ActivityPanel
          activity={selectedActivity}
          relationships={data.relationships}
          activityById={lookups.activityById}
          wbsById={lookups.wbsById}
          calendarById={lookups.calendarById}
          hoursPerDay={lookups.hoursPerDay}
          hasBaseline={data.detail.summary.has_baseline}
          onSelectActivity={(uid) => {
            const code = lookups.activityById.get(uid)?.activity_id
            if (code) setSelectedCode(code)
          }}
          onClose={() => setSelectedCode(null)}
          ids={ids}
          change={selectedChange && { heading: `Changes vs version ${prev?.number ?? 'before'}`, change: selectedChange }}
        />
      )}
    </div>
  )
}
