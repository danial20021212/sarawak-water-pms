import { useRef, useState } from 'react'
import type { ChangeEvent } from 'react'
import type { ImportDetail, Project } from '../types/api'
import { ApiError, uploadSchedule } from '../api/client'
import type { Placement } from '../lib/useWorkspace'
import { formatDate } from '../lib/format'

interface Props {
  imports: ImportDetail[]
  projects: Project[]
  placements: Map<string, Placement>
  selectedId: string | null
  onSelect: (id: string) => void
  /** Called after a successful upload with the new import. */
  onUploaded: (detail: ImportDetail) => void
  /** Opens the "where does this import belong" dialog for the selected standalone import. */
  onPlace: () => void
}

const ACCEPT = '.xer,.xml,.mpp'

/** "2026-12-12T10:15:00.123456" (UTC) → "2026-12-12 10:15 UTC", without converting. */
function uploadedLabel(value: string): string {
  const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(value)
  return m ? `${m[1]} ${m[2]} UTC` : value
}

export default function SchedulePicker({
  imports,
  projects,
  placements,
  selectedId,
  onSelect,
  onUploaded,
  onPlace,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [progress, setProgress] = useState<number | null>(null)
  const [uploading, setUploading] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function handleFile(ev: ChangeEvent<HTMLInputElement>) {
    const file = ev.target.files?.[0]
    ev.target.value = '' // allow picking the same file again
    if (!file) return
    setError(null)
    setUploading(file.name)
    setProgress(0)
    try {
      const detail = await uploadSchedule(file, setProgress)
      onUploaded(detail)
    } catch (err) {
      const status = err instanceof ApiError && err.status ? ` (HTTP ${err.status})` : ''
      setError(`Upload of "${file.name}" failed${status}: ${err instanceof Error ? err.message : String(err)}`)
    } finally {
      setUploading(null)
      setProgress(null)
    }
  }

  const pct = progress == null ? null : Math.round(progress * 100)
  const standalone = imports.filter((imp) => !placements.has(imp.id))
  const selectedIsStandalone = selectedId != null && !placements.has(selectedId)
  const empty = imports.length === 0 && projects.length === 0

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-3">
        <label className="text-sm text-slate-600" htmlFor="import-select">
          Schedule
        </label>
        <select
          id="import-select"
          className="max-w-[560px] min-w-[320px] rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
          value={selectedId ?? ''}
          onChange={(e) => e.target.value && onSelect(e.target.value)}
          disabled={empty}
        >
          {empty && <option value="">No imports yet: upload a file</option>}
          {projects.map((project) => (
            <optgroup key={project.id} label={`${project.name ?? 'Unnamed project'}${project.p6_project_id ? ` (${project.p6_project_id})` : ''}`}>
              {[...project.versions]
                .sort((a, b) => b.number - a.number)
                .map((v) => (
                  <option key={v.import_id} value={v.import_id}>
                    v{v.number}
                    {v.label ? ` · ${v.label}` : ''} · {v.filename} · data date {formatDate(v.data_date)}
                  </option>
                ))}
            </optgroup>
          ))}
          {standalone.length > 0 && (
            <optgroup label="Standalone imports">
              {standalone.map((imp) => (
                <option key={imp.id} value={imp.id}>
                  {imp.project.name ?? imp.filename} · {imp.filename} · {uploadedLabel(imp.uploaded_at)}
                </option>
              ))}
            </optgroup>
          )}
        </select>
        {selectedIsStandalone && (
          <button
            type="button"
            className="rounded border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
            onClick={onPlace}
          >
            Add to project…
          </button>
        )}
        <span className="text-sm text-slate-400">or</span>
        <button
          type="button"
          className="rounded bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-60"
          onClick={() => inputRef.current?.click()}
          disabled={uploading != null}
        >
          {uploading ? 'Uploading…' : 'Upload schedule'}
        </button>
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPT}
          className="hidden"
          onChange={handleFile}
          data-testid="schedule-file"
        />
        <span className="text-xs text-slate-400">.xer, .xml or .mpp</span>
      </div>

      {uploading && (
        <div className="flex items-center gap-3 text-sm text-slate-600">
          <div className="h-2 w-64 overflow-hidden rounded bg-slate-200">
            <div
              className={`h-full bg-blue-600 transition-all ${pct == null ? 'w-full animate-pulse' : ''}`}
              style={pct == null ? undefined : { width: `${pct}%` }}
            />
          </div>
          <span>
            {pct == null || pct >= 100 ? `Processing ${uploading}…` : `Uploading ${uploading}: ${pct}%`}
          </span>
        </div>
      )}

      {error && (
        <div className="flex items-start justify-between gap-3 rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
          <span>{error}</span>
          <button type="button" className="text-red-600 hover:text-red-900" onClick={() => setError(null)}>
            ✕
          </button>
        </div>
      )}
    </div>
  )
}
