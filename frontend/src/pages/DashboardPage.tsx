// Dashboard tab: a plain summary of one project version for a project manager.
// Everything shown comes from GET /api/dashboard and GET /api/projects/{id}/dashboard; this page
// only formats it. A null is shown as "–".
import { useEffect, useMemo, useState } from 'react'
import type { ImportDetail, PortfolioItem, ProjectDashboard } from '../types/api'
import { ApiError, API_URL, getImport, getPortfolio, getProjectDashboard } from '../api/client'
import { errorText } from '../lib/useWorkspace'
import { formatDate, formatPercent, text } from '../lib/format'
import { idDisplayWithRows } from '../lib/displayId'
import { WarningBox } from '../components/CompareParts'
import {
  AttentionList,
  FinishChart,
  MilestoneList,
  Panel,
  PortfolioCard,
  ProgressBar,
  StatusPill,
  Tile,
  VersionHistory,
} from '../components/DashboardParts'
import { ageText, days, referenceLabel, statusBarColor, statusValueColor } from '../lib/dashboardText'

export interface DashboardSelection {
  projectId: string | null
  /** null = the latest version. */
  version: number | null
}

interface Props {
  selection: DashboardSelection
  onSelectionChange: (s: DashboardSelection) => void
  /** Opens the Changes or Baseline variance tab for this import. */
  onOpenTab: (tab: 'changes' | 'variance', importId: string) => void
}

/** "The server is not running" for a failed connection, else the backend's message. */
function loadErrorText(err: unknown): string {
  if (err instanceof ApiError && err.status === 0) {
    return `The schedule server is not running or cannot be reached (${API_URL}).`
  }
  return errorText(err)
}

function ErrorBox({ message, onRetry, testId }: { message: string; onRetry: () => void; testId?: string }) {
  return (
    <div
      className="flex flex-wrap items-center gap-3 rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800"
      data-testid={testId}
    >
      <span>{message}</span>
      <button
        type="button"
        onClick={onRetry}
        className="rounded border border-red-300 bg-white px-2.5 py-1 text-sm text-red-800 hover:bg-red-100"
      >
        Retry
      </button>
    </div>
  )
}

export default function DashboardPage({ selection, onSelectionChange, onOpenTab }: Props) {
  // Bumped by Retry so the effects run again.
  const [attempt, setAttempt] = useState(0)
  const retry = () => setAttempt((n) => n + 1)

  // ---- portfolio
  const [portfolio, setPortfolio] = useState<{ attempt: number; items?: PortfolioItem[]; error?: string } | null>(null)
  useEffect(() => {
    const ctrl = new AbortController()
    getPortfolio(ctrl.signal)
      .then((items) => setPortfolio({ attempt, items }))
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) setPortfolio({ attempt, error: loadErrorText(err) })
      })
    return () => ctrl.abort()
  }, [attempt])
  const items = portfolio?.attempt === attempt ? portfolio.items : undefined
  const portfolioError = portfolio?.attempt === attempt ? portfolio.error : undefined

  // Default: the first project. A remembered project that no longer exists falls back too.
  const projectId =
    items && (items.some((i) => i.project.id === selection.projectId) ? selection.projectId : (items[0]?.project.id ?? null))
  const version = projectId === selection.projectId ? selection.version : null

  // ---- one project's dashboard (+ the import detail, for how IDs are shown)
  const key = projectId ? `${projectId}:${version ?? 'latest'}:${attempt}` : null
  const [dash, setDash] = useState<{
    key: string
    result?: ProjectDashboard
    detail?: ImportDetail | null
    error?: string
  } | null>(null)
  // A version that the backend doesn't know (404): shown once, then the latest is loaded.
  const [versionNotice, setVersionNotice] = useState<{ projectId: string; message: string } | null>(null)

  useEffect(() => {
    if (!key || !projectId) return
    const ctrl = new AbortController()
    const s = ctrl.signal
    getProjectDashboard(projectId, version, s)
      .then(async (result) => {
        // activity_id_source isn't in the dashboard; the import detail says whether IDs are row numbers.
        const detail = await getImport(result.version.import_id, s).catch((err: unknown) => {
          if (s.aborted) throw err
          return null
        })
        setDash({ key, result, detail })
      })
      .catch((err: unknown) => {
        if (s.aborted) return
        if (err instanceof ApiError && err.status === 404 && version != null) {
          setVersionNotice({ projectId, message: `${err.message} Showing the latest version instead.` })
          onSelectionChange({ projectId, version: null })
          return
        }
        setDash({ key, error: loadErrorText(err) })
      })
    return () => ctrl.abort()
    // onSelectionChange is a setter from App; key covers projectId and version.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  const current = dash && dash.key === key ? dash : null
  const d = current?.result
  const ids = useMemo(
    () =>
      idDisplayWithRows(
        current?.detail?.project.activity_id_source === 'unique_id',
        [],
        d?.needs_attention ?? [],
        (d?.upcoming_milestones ?? []).map((m) => ({ activity_id: m.activity_id, task_id: m.task_id })),
      ),
    [current?.detail, d],
  )

  const selectProject = (id: string) => {
    setVersionNotice(null)
    onSelectionChange({ projectId: id, version: null })
  }

  // ---- page states
  if (portfolioError) {
    return (
      <div className="p-6">
        <ErrorBox message={`Could not load the dashboard: ${portfolioError}`} onRetry={retry} testId="dashboard-error" />
      </div>
    )
  }
  if (!items) return <div className="p-6 text-sm text-slate-500">Loading the dashboard…</div>
  if (items.length === 0) {
    return (
      <div className="p-6 text-sm text-slate-600" data-testid="dashboard-empty">
        No projects yet. Upload a schedule on the Schedule page and place it in a project.
      </div>
    )
  }

  return (
    <div className="h-full overflow-y-auto bg-slate-50">
      <div className="mx-auto max-w-6xl space-y-4 p-4">
        {/* 1. project cards */}
        <div className="flex gap-3 overflow-x-auto pb-1" role="group" aria-label="Projects">
          {items.map((item) => (
            <PortfolioCard
              key={item.project.id}
              item={item}
              selected={item.project.id === projectId}
              onClick={() => selectProject(item.project.id)}
            />
          ))}
        </div>

        {versionNotice && versionNotice.projectId === projectId && (
          <p className="rounded border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900" data-testid="version-notice">
            {versionNotice.message}
          </p>
        )}

        {!current && <p className="text-sm text-slate-500">Loading the project…</p>}
        {current?.error && (
          <ErrorBox message={`Could not load this project: ${current.error}`} onRetry={retry} testId="project-error" />
        )}
        {d && (
          <ProjectView
            d={d}
            ids={ids}
            idsUnknown={current?.detail === null}
            onVersion={(n) => {
              setVersionNotice(null)
              onSelectionChange({ projectId: d.project.id, version: n === d.versions.at(-1)?.number ? null : n })
            }}
            onOpenTab={onOpenTab}
          />
        )}
      </div>
    </div>
  )
}

function ProjectView({
  d,
  ids,
  idsUnknown,
  onVersion,
  onOpenTab,
}: {
  d: ProjectDashboard
  ids: ReturnType<typeof idDisplayWithRows>
  idsUnknown: boolean
  onVersion: (n: number) => void
  onOpenTab: Props['onOpenTab']
}) {
  const ref = referenceLabel(d.reference)
  const t = d.thresholds
  const slip = d.slip_days
  const nothingYet = 'Nothing to compare with yet'

  const slipValue = slip == null ? '–' : slip === 0 ? 'No change' : slip > 0 ? `${days(slip)} later` : `${days(-slip)} earlier`
  const slipHelper =
    d.reference.type == null
      ? nothingYet
      : slip == null
        ? 'A finish date is missing, see above'
        : `${d.reference.type === 'baseline' ? 'Baseline' : `Version ${text(d.reference.version)}`} finish: ${formatDate(d.reference.finish)}`

  const seeAll =
    d.reference.type === 'baseline'
      ? { tab: 'variance' as const, label: 'See all changes (Baseline variance tab)' }
      : d.reference.type === 'previous_version'
        ? { tab: 'changes' as const, label: 'See all changes (Changes tab)' }
        : null

  return (
    <div className="space-y-4">
      {/* 2. status banner */}
      <section
        className={`rounded border border-l-8 border-slate-200 bg-white px-4 py-3 ${statusBarColor(d.schedule_status)}`}
        data-testid="status-banner"
      >
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-base font-semibold text-slate-700">{text(d.project.name)}</h1>
          <StatusPill status={d.schedule_status} large />
        </div>
        <p className="mt-2 text-2xl leading-snug font-semibold text-slate-900" data-testid="headline">
          {d.headline}
        </p>
        <p className="mt-1 text-sm text-slate-500" data-testid="status-reason">
          {d.status_reason}
        </p>
        <p className="mt-2 text-xs text-slate-500" data-testid="threshold-note">
          Delayed means the finish is more than {days(t.delayed_after_days)} later than{' '}
          {ref ?? 'the baseline (or, without one, the previous version)'}. Critical means more than{' '}
          {days(t.critical_after_days)}.
        </p>
      </section>

      {/* 3. version line */}
      <div className="flex flex-wrap items-center gap-3 text-sm text-slate-700">
        <span data-testid="dashboard-version-line">
          Version {d.version.number} · {d.version.source_file} · data date {formatDate(d.version.data_date)}{' '}
          {ageText(d.version.data_age_days)}
        </span>
        <label className="ml-auto flex items-center gap-2 text-sm">
          <span className="text-slate-500">Version</span>
          <select
            value={d.version.number}
            onChange={(e) => onVersion(Number(e.target.value))}
            className="rounded border border-slate-300 bg-white px-2 py-1 text-sm"
            data-testid="dashboard-version-select"
          >
            {d.versions.map((v) => (
              <option key={v.number} value={v.number}>
                {`Version ${v.number}${v.label ? ` · ${v.label}` : ''}`}
              </option>
            ))}
          </select>
        </label>
      </div>

      {/* 4. key numbers */}
      <div className="flex flex-wrap items-start gap-2" data-testid="tiles">
        <Tile
          title="Planned finish"
          value={formatDate(d.version.planned_finish)}
          helper="When this version says the project ends"
          testId="tile-finish"
        />
        <Tile
          title={ref ? `Finish compared with ${ref}` : 'Finish compared with an earlier plan'}
          value={slipValue}
          helper={slipHelper}
          valueClass={statusValueColor(d.schedule_status)}
          testId="tile-slip"
        />
        <Tile
          title="Activities finishing later"
          value={text(d.kpis.delayed_count)}
          helper={ref ? `Than in ${ref}` : nothingYet}
          testId="tile-later"
        />
        <Tile
          title="Edited by the planner"
          value={text(d.kpis.edited_count)}
          helper={ref ? `Since ${ref}` : nothingYet}
          testId="tile-edited"
        />
        <Tile
          title="Critical activities"
          value={text(d.kpis.critical_count)}
          helper="No room to slip without moving the finish date"
          testId="tile-critical"
        />
        <Tile
          title="Overall complete"
          value={formatPercent(d.progress.overall_percent)}
          helper={
            <details data-testid="progress-method">
              <summary className="cursor-pointer text-blue-700">How is this calculated?</summary>
              <p className="mt-1">{d.progress.method}</p>
            </details>
          }
          testId="tile-complete"
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {/* 5. finish date across versions */}
        <Panel title="Finish date across versions" testId="chart-panel">
          <FinishChart versions={d.versions} selected={d.version.number} />
        </Panel>

        {/* 6. needs attention */}
        <Panel
          title="Needs attention"
          testId="attention"
          action={
            seeAll && (
              <button
                type="button"
                className="text-sm text-blue-700 hover:underline"
                onClick={() => onOpenTab(seeAll.tab, d.version.import_id)}
                data-testid="see-all-changes"
              >
                {seeAll.label}
              </button>
            )
          }
        >
          {ref && <p className="mb-2 text-xs text-slate-500">Activities that finish later than in {ref}.</p>}
          <AttentionList items={d.needs_attention} ids={ids} hasReference={d.reference.type != null} />
        </Panel>

        {/* 7. upcoming milestones */}
        <Panel title="Upcoming milestones" testId="milestones">
          <MilestoneList
            items={d.upcoming_milestones}
            ids={ids}
            total={d.milestones_total}
            complete={d.milestones_complete}
            referenceName={ref}
          />
        </Panel>

        {/* 8. progress */}
        <Panel title="Progress" testId="progress">
          <ProgressBar buckets={d.progress.buckets} />
        </Panel>
      </div>

      {/* 9. version history */}
      <Panel title="Version history">
        <VersionHistory versions={d.versions} selected={d.version.number} />
      </Panel>

      {/* 10. warnings and notes */}
      {idsUnknown && (
        <p className="text-xs text-slate-500">
          Could not load this version&apos;s file details, so IDs are shown as stored (Unique IDs for MS Project files).
        </p>
      )}
      {d.warnings.length > 0 && (
        <WarningBox title={`Please check (${d.warnings.length})`} testId="dashboard-warnings">
          <ul className="mt-1 list-disc pl-5">
            {d.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </WarningBox>
      )}
      <details className="rounded border border-slate-200 bg-white px-4 py-2 text-sm" data-testid="dashboard-notes">
        <summary className="cursor-pointer font-semibold text-slate-800">About these numbers</summary>
        {d.notes.length === 0 ? (
          <p className="mt-2 text-slate-500">No notes from the server.</p>
        ) : (
          <ul className="mt-2 list-disc space-y-1 pl-5 text-slate-700">
            {d.notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-xs text-slate-500">
          As of {formatDate(d.as_of_date)}. A “–” means the value is not available.
        </p>
      </details>
    </div>
  )
}
