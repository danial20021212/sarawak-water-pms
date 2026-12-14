import { useEffect, useMemo, useState } from 'react'
import type { VarianceResult } from '../types/api'
import { getVariance } from '../api/client'
import { errorText, type Lookups, type ScheduleData } from '../lib/useWorkspace'
import { fieldLabel, formatCalendarDays } from '../lib/changes'
import { formatDateTime } from '../lib/format'
import { idDisplayWithRows } from '../lib/displayId'
import ChangeTable from '../components/ChangeTable'
import ActivityPanel from '../components/ActivityPanel'
import { ActivityRefTable, Card, NotesBox, SectionBlock, UnmatchedWarning } from '../components/CompareParts'

interface Props {
  data: ScheduleData
  lookups: Lookups
}

/**
 * Current values against the baseline stored in the same file.
 * Only mount this when data.detail.summary.has_baseline is true: the endpoint returns 409 otherwise.
 */
export default function VariancePage({ data, lookups }: Props) {
  const [state, setState] = useState<{ id: string; result?: VarianceResult; error?: string } | null>(null)
  const [selectedCode, setSelectedCode] = useState<string | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    getVariance(data.id, ctrl.signal)
      .then((result) => setState({ id: data.id, result }))
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) setState({ id: data.id, error: errorText(err) })
      })
    return () => ctrl.abort()
  }, [data.id])

  const result = state?.id === data.id ? state.result : undefined
  const changeByCode = useMemo(
    () => new Map((result?.changed_activities ?? []).map((c) => [c.activity_id, c])),
    [result],
  )
  const ids = useMemo(
    () =>
      idDisplayWithRows(
        lookups.rowNumbers,
        data.activities,
        result?.not_in_baseline ?? [],
        result?.changed_activities ?? [],
      ),
    [lookups.rowNumbers, data.activities, result],
  )

  if (state?.id === data.id && state.error) {
    return (
      <div className="m-4 rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
        Could not load the baseline variance: {state.error}
      </div>
    )
  }
  if (!result) return <div className="p-6 text-sm text-slate-500">Comparing with the baseline…</div>

  const s = result.summary
  const selectedChange = selectedCode ? changeByCode.get(selectedCode) : undefined
  const selectedActivity = selectedCode ? lookups.activityByCode.get(selectedCode) : undefined

  return (
    <div className="flex h-full min-h-0">
      <div className="min-w-0 flex-1 space-y-5 overflow-y-auto p-4" data-testid="variance">
        <p className="text-sm text-slate-600">
          {result.baseline_source}. Compared fields: {result.fields_compared.map(fieldLabel).join(', ')}.
        </p>

        <div className="flex flex-wrap gap-2">
          <Card
            title="Project finish vs baseline"
            value={formatCalendarDays(s.project_finish.difference_calendar_days)}
            detail={`${formatDateTime(s.project_finish.from)} → ${formatDateTime(s.project_finish.to)}`}
            tone={(s.project_finish.difference_calendar_days ?? 0) > 0 ? 'red' : undefined}
            testId="var-finish"
          />
          <Card
            title="Activities compared"
            value={s.activities_compared}
            detail={`${s.activities_changed} differ from the baseline`}
          />
          <Card
            title="Edited since the baseline"
            value={s.activities_input_changed}
            detail={ids.list(s.input_changed_activity_ids) || 'none'}
            tone="amber"
            testId="var-edited"
          />
          <Card
            title="Finish later than baseline"
            value={s.activities_delayed}
            tone={s.activities_delayed > 0 ? 'red' : undefined}
            testId="var-delayed"
          />
          <Card title="Not in the baseline" value={s.activities_not_in_baseline} />
        </div>

        <UnmatchedWarning items={result.unmatched_activities} ids={ids} />

        <SectionBlock title={`Activities that differ from the baseline (${result.changed_activities.length})`}>
          {result.changed_activities.length === 0 ? (
            <p className="text-sm text-slate-500">Every compared activity matches its baseline.</p>
          ) : (
            <ChangeTable mode="variance" changes={result.changed_activities} selectedCode={selectedCode} onSelect={setSelectedCode} ids={ids} />
          )}
        </SectionBlock>

        <SectionBlock title={`Activities not in the baseline (${result.not_in_baseline.length})`}>
          <ActivityRefTable items={result.not_in_baseline} empty="Every activity has baseline values." ids={ids} />
        </SectionBlock>

        <NotesBox notes={result.notes} />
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
          change={selectedChange && { heading: 'Changes vs baseline', change: selectedChange }}
        />
      )}
    </div>
  )
}
