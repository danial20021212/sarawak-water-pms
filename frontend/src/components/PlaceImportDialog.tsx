import { useEffect, useState } from 'react'
import type { ImportDetail, Project, ProjectSuggestions, VersionAdded } from '../types/api'
import { addVersion, ApiError, createProject, getProjectSuggestions } from '../api/client'
import { errorText, type Placement } from '../lib/useWorkspace'
import { formatDate, formatNumber, text } from '../lib/format'

interface Props {
  detail: ImportDetail
  projects: Project[]
  placements: Map<string, Placement>
  /** Called after a project or version was created, so the lists can be reloaded. */
  onChanged: () => Promise<void> | void
  onClose: () => void
}

type Done =
  | { kind: 'version'; added: VersionAdded }
  | { kind: 'project'; project: Project }

const button =
  'rounded px-3 py-1.5 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50'

/**
 * Offers where to put a new import: as the next version of a suggested project, as a new
 * project, or nowhere. Nothing is added unless the user clicks one of the buttons.
 */
export default function PlaceImportDialog({ detail, projects, placements, onChanged, onClose }: Props) {
  const [suggestions, setSuggestions] = useState<ProjectSuggestions | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [label, setLabel] = useState('')
  const [newName, setNewName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<Done | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    getProjectSuggestions(detail.id, ctrl.signal)
      .then((result) => {
        setSuggestions(result)
        // Placed elsewhere meanwhile: reload the projects so its name and version can be shown.
        if (result.already_in_project) void onChanged()
      })
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) setLoadError(errorText(err))
      })
    return () => ctrl.abort()
    // Load once per import; onChanged only reloads lists.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail.id])

  async function run(action: () => Promise<Done>) {
    setBusy(true)
    setError(null)
    try {
      const result = await action()
      setDone(result)
      await onChanged()
    } catch (err) {
      const status = err instanceof ApiError && err.status ? ` (HTTP ${err.status})` : ''
      setError(`Not added${status}: ${errorText(err)}`)
      // A 409 means the import was placed meanwhile: reload so the picker shows where.
      if (err instanceof ApiError && err.status === 409) await onChanged()
    } finally {
      setBusy(false)
    }
  }

  const labelValue = label.trim() || null
  const alreadyIn = suggestions?.already_in_project
  const existing = placements.get(detail.id)
  const alreadyProject = alreadyIn ? projects.find((p) => p.id === alreadyIn) : undefined

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-6">
      <div
        className="w-full max-w-2xl rounded-lg bg-white shadow-xl"
        role="dialog"
        aria-modal="true"
        aria-labelledby="place-title"
        data-testid="place-dialog"
      >
        <header className="border-b border-slate-200 px-5 py-4">
          <h2 id="place-title" className="text-lg font-semibold text-slate-900">
            Where does this import belong?
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            {detail.filename} · {text(detail.project.name)} · P6 project ID {text(detail.project.project_id)} · data date{' '}
            {formatDate(detail.project.data_date)}
          </p>
        </header>

        <div className="space-y-4 px-5 py-4">
          {done ? (
            <DoneView done={done} />
          ) : loadError ? (
            <p className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
              Could not load project suggestions: {loadError}
            </p>
          ) : !suggestions ? (
            <p className="text-sm text-slate-500">Looking for matching projects…</p>
          ) : alreadyIn ? (
            <p className="rounded border border-blue-200 bg-blue-50 px-3 py-2 text-sm text-blue-900" data-testid="already-in-project">
              This import is already in {alreadyProject ? `project “${text(alreadyProject.name)}”` : 'a project'}
              {existing ? ` as version ${existing.version.number}` : ''}. It can’t be added again.
            </p>
          ) : (
            <>
              <label className="block text-sm">
                <span className="text-slate-600">Version label (optional)</span>
                <input
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                  placeholder="e.g. Revised programme, March update"
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                  data-testid="version-label"
                />
              </label>

              <section>
                <h3 className="mb-2 text-sm font-semibold text-slate-800">Suggested projects</h3>
                {suggestions.suggestions.length === 0 ? (
                  <p className="text-sm text-slate-500">No existing project looks like this file.</p>
                ) : (
                  <ul className="space-y-2">
                    {suggestions.suggestions.map((s) => (
                      <li
                        key={s.project_id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded border border-slate-200 px-3 py-2"
                        data-testid="suggestion"
                      >
                        <div className="min-w-0 text-sm">
                          <div className="font-medium text-slate-900">{text(s.project_name)}</div>
                          <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                            <span>P6 ID {text(s.p6_project_id)}</span>
                            {s.project_id_match ? (
                              <span className="rounded bg-green-100 px-1.5 py-0.5 font-medium text-green-800">
                                Project ID matches
                              </span>
                            ) : s.matched_on === 'activity_id_and_name' ? (
                              // One side has no project ID (MS Project), so there was nothing to compare.
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">
                                No project ID to compare
                              </span>
                            ) : (
                              <span className="rounded bg-amber-100 px-1.5 py-0.5 font-medium text-amber-800">
                                Different project ID
                              </span>
                            )}
                            <span>Latest: version {s.latest_version}</span>
                            {s.identical_to_latest === true && (
                              // The backend only warns about this, so adding stays possible.
                              <span
                                className="rounded bg-amber-100 px-1.5 py-0.5 font-medium text-amber-800"
                                data-testid="identical-badge"
                              >
                                Identical to the latest version
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 text-xs text-slate-600">
                            <span className="font-semibold text-slate-800">
                              {formatNumber(s.shared_activity_ids_percent)}% of activity IDs shared
                            </span>{' '}
                            ({s.shared_activity_ids} shared, {s.only_in_import} only in this file,{' '}
                            {s.only_in_project} only in the project)
                          </div>
                          {s.matched_on === 'activity_id_and_name' && (
                            <div className="mt-0.5 text-xs text-slate-500" data-testid="matched-on-note">
                              Matched on activity ID and name (this file has no project ID)
                            </div>
                          )}
                        </div>
                        <button
                          type="button"
                          disabled={busy}
                          className={`${button} bg-blue-600 text-white hover:bg-blue-700`}
                          onClick={() =>
                            run(async () => ({
                              kind: 'version',
                              added: await addVersion(s.project_id, { import_id: detail.id, label: labelValue }),
                            }))
                          }
                        >
                          Add as version {s.latest_version + 1}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                <p className="mt-2 text-xs text-slate-500">{suggestions.note}</p>
              </section>

              <section className="flex flex-wrap items-end gap-2 border-t border-slate-200 pt-4">
                <label className="block min-w-[240px] flex-1 text-sm">
                  <span className="text-slate-600">New project name (optional)</span>
                  <input
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    placeholder={detail.project.name ?? 'Name from the file'}
                    className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                  />
                </label>
                <button
                  type="button"
                  disabled={busy}
                  className={`${button} border border-slate-300 bg-white text-slate-800 hover:bg-slate-50`}
                  onClick={() =>
                    run(async () => ({
                      kind: 'project',
                      project: await createProject({
                        import_id: detail.id,
                        name: newName.trim() || null,
                        label: labelValue,
                      }),
                    }))
                  }
                >
                  Create a new project
                </button>
              </section>
            </>
          )}

          {error && (
            <p className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" data-testid="place-error">
              {error}
            </p>
          )}
        </div>

        <footer className="flex justify-end gap-2 border-t border-slate-200 px-5 py-3">
          {done || alreadyIn ? (
            <button type="button" className={`${button} bg-slate-800 text-white hover:bg-slate-900`} onClick={onClose}>
              Done
            </button>
          ) : (
            <button
              type="button"
              className={`${button} border border-slate-300 bg-white text-slate-800 hover:bg-slate-50`}
              onClick={onClose}
              disabled={busy}
            >
              Keep as standalone import
            </button>
          )}
        </footer>
      </div>
    </div>
  )
}

function DoneView({ done }: { done: Done }) {
  if (done.kind === 'project') {
    return (
      <p className="rounded border border-green-200 bg-green-50 px-3 py-2 text-sm text-green-900" data-testid="place-done">
        Created project “{text(done.project.name)}” with this import as version 1.
      </p>
    )
  }
  const { project, version, warnings } = done.added
  return (
    <div className="space-y-2" data-testid="place-done">
      <p className="rounded border border-green-200 bg-green-50 px-3 py-2 text-sm text-green-900">
        Added as version {version.number} of “{text(project.name)}”
        {version.label ? ` (${version.label})` : ''}.
      </p>
      {warnings && warnings.length > 0 && (
        <div className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" data-testid="place-warnings">
          <p className="font-medium">Please check:</p>
          <ul className="list-disc pl-5">
            {warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
