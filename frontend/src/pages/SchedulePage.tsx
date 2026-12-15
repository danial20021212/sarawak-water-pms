// The Schedule section: sub-tabs (Gantt, Changes, Baseline variance), the schedule picker and
// the project header, then the chosen page. Moved out of App unchanged; App keeps the state.
import type { ReactNode } from 'react'
import type { ImportDetail } from '../types/api'
import type { Workspace } from '../lib/useWorkspace'
import GanttPage from './GanttPage'
import ChangesPage from './ChangesPage'
import VariancePage from './VariancePage'
import SchedulePicker from '../components/SchedulePicker'
import ProjectHeader from '../components/ProjectHeader'

export type ScheduleTab = 'gantt' | 'changes' | 'variance'

interface Props {
  ws: Workspace
  tab: ScheduleTab
  onTab: (tab: ScheduleTab) => void
  /** Opens the "where does this import belong" dialog. */
  onPlace: (detail: ImportDetail) => void
  /** Shown at the right of the tab row. */
  actions?: ReactNode
  /** Shown under the project header: the version's approval status and actions. */
  versionBar?: ReactNode
  /** Shown at the right of the schedule views (the AI chat). */
  sidePanel?: ReactNode
}

/** The warning shown when the file links to a baseline project it does not contain. */
function missingBaselineWarning(detail: ImportDetail | undefined): string | null {
  if (!detail || detail.summary.has_baseline || detail.project.baseline_project_id == null) return null
  return (
    detail.warnings?.find((w) => /baseline project/i.test(w) && /not\s+included/i.test(w)) ??
    `The file links to baseline project ${detail.project.baseline_project_id}, but that baseline is not included.`
  )
}

export default function SchedulePage({ ws, tab, onTab, onPlace, actions, versionBar, sidePanel }: Props) {
  const { current, lookups } = ws
  const hasBaseline = current?.detail.summary.has_baseline ?? false
  const baselineWarning = missingBaselineWarning(current?.detail)

  // The variance tab only exists for imports with a baseline; fall back to the Gantt otherwise.
  const activeTab: ScheduleTab = tab === 'variance' && current && !hasBaseline ? 'gantt' : tab

  const tabs: { id: ScheduleTab; label: string }[] = [
    { id: 'gantt', label: 'Gantt' },
    { id: 'changes', label: 'Changes' },
    ...(hasBaseline ? [{ id: 'variance' as const, label: 'Baseline variance' }] : []),
  ]

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center gap-4 border-b border-slate-200 bg-white px-4">
        <div className="flex gap-1" role="tablist" aria-label="Schedule views">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={activeTab === t.id}
              onClick={() => onTab(t.id)}
              className={`border-b-2 px-3 py-3 text-sm ${
                activeTab === t.id
                  ? 'border-blue-600 font-medium text-slate-900'
                  : 'border-transparent text-slate-500 hover:text-slate-900'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
        {baselineWarning && (
          <span
            className="max-w-xl truncate rounded bg-amber-100 px-2 py-1 text-xs text-amber-900"
            title={baselineWarning}
            data-testid="baseline-warning"
          >
            No baseline variance: {baselineWarning}
          </span>
        )}
        {actions}
      </div>

      <div className="shrink-0 space-y-3 border-b border-slate-200 bg-slate-50 px-4 py-3">
        <SchedulePicker
          imports={ws.imports}
          projects={ws.projects}
          placements={ws.placements}
          selectedId={ws.selectedId}
          onSelect={ws.selectImport}
          onUploaded={(detail) => {
            ws.addImport(detail)
            onPlace(detail)
          }}
          onPlace={() => current && onPlace(current.detail)}
        />
        {ws.listError && <p className="text-sm text-red-700">{ws.listError}</p>}
        {ws.loadError && (
          <p className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
            Could not load this schedule: {ws.loadError}
          </p>
        )}
        {current && <ProjectHeader detail={current.detail} problems={ws.problems} placement={ws.placement} />}
        {current && versionBar}
      </div>

      <div className="flex min-h-0 flex-1">
        <div className="min-h-0 min-w-0 flex-1">
          {ws.loading && <div className="p-6 text-sm text-slate-500">Loading schedule…</div>}
          {!ws.selectedId && !ws.listError && (
            <div className="p-6 text-sm text-slate-500">Upload a schedule file to see its Gantt chart.</div>
          )}
          {current && lookups && activeTab === 'gantt' && (
            <GanttPage key={current.id} data={current} lookups={lookups} compare={ws.compare} />
          )}
          {current && lookups && activeTab === 'changes' && (
            <ChangesPage key={current.id} data={current} lookups={lookups} placement={ws.placement} compare={ws.compare} />
          )}
          {current && lookups && activeTab === 'variance' && (
            <VariancePage key={current.id} data={current} lookups={lookups} />
          )}
        </div>
        {current && sidePanel}
      </div>
    </div>
  )
}
