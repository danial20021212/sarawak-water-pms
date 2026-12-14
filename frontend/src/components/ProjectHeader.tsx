import type { ImportDetail } from '../types/api'
import { formatDateTime, text } from '../lib/format'
import type { Placement } from '../lib/useWorkspace'

interface Props {
  detail: ImportDetail
  /** Extra notes from the page (data that cannot be drawn). */
  problems: string[]
  /** Project and version this import belongs to, if any. */
  placement: Placement | null
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: 'red' }) {
  return (
    <div className="rounded border border-slate-200 bg-white px-3 py-1.5">
      <div className={`text-lg leading-tight font-semibold ${tone === 'red' ? 'text-red-600' : 'text-slate-900'}`}>
        {value}
      </div>
      <div className="text-xs text-slate-500">{label}</div>
    </div>
  )
}

function DateItem({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div>
      <div className="text-xs text-slate-500">{label}</div>
      <div className="text-sm font-medium text-slate-800 tabular-nums">{formatDateTime(value)}</div>
    </div>
  )
}

export default function ProjectHeader({ detail, problems, placement }: Props) {
  const { project, summary } = detail
  const warnings = [...(detail.warnings ?? []), ...problems]
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-x-8 gap-y-2">
        <div className="min-w-0">
          <div className="text-xs text-slate-500">
            {text(project.project_id)} · {detail.filename}
            {project.file_application ? ` · ${project.file_application}` : ''}
            {project.file_type ? ` (${project.file_type})` : ''}
          </div>
          <h1 className="text-xl font-semibold text-slate-900">{text(project.name)}</h1>
          <div className="text-xs text-slate-600" data-testid="version-line">
            {placement
              ? `Version ${placement.version.number} of “${placement.project.name ?? 'Unnamed project'}”${
                  placement.version.label ? ` · ${placement.version.label}` : ''
                }`
              : 'Standalone import (not in a project)'}
          </div>
        </div>
        <DateItem label="Data date" value={project.data_date} />
        <DateItem label="Planned start" value={project.planned_start} />
        <DateItem label="Finish" value={project.finish} />
        <div className="ml-auto flex flex-wrap gap-2">
          <Stat label="Activities" value={summary.activities} />
          <Stat label="Milestones" value={summary.milestones} />
          <Stat label="Relationships" value={summary.relationships} />
          <Stat label="Critical" value={summary.critical_activities} tone="red" />
        </div>
      </div>
      {warnings.length > 0 && (
        <details className="rounded border border-amber-200 bg-amber-50 px-3 py-1.5 text-sm text-amber-900">
          <summary className="cursor-pointer">
            {warnings.length} note{warnings.length === 1 ? '' : 's'} about this file
          </summary>
          <ul className="mt-1 list-disc pl-5">
            {warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}
