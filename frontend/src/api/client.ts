import type {
  Activity,
  AddVersionRequest,
  Calendar,
  CompareResult,
  CreateProjectRequest,
  PortfolioItem,
  ProjectDashboard,
  ImportDetail,
  Project,
  ProjectSuggestions,
  Relationship,
  ValidationError,
  VarianceResult,
  VersionAdded,
  WbsNode,
} from '../types/api'

export const API_URL = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/+$/, '')

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function isValidationError(value: unknown): value is ValidationError {
  return typeof value === 'object' && value !== null && 'msg' in value && 'loc' in value
}

/**
 * Turns an error response body into a readable message.
 * FastAPI sends `detail` as a string for HTTPException (400, 404, 413, 415, 422 from the parser)
 * and as an array of ValidationError for request validation errors (422).
 */
export function errorMessage(status: number, statusText: string, body: string): string {
  try {
    const parsed: unknown = JSON.parse(body)
    if (typeof parsed === 'object' && parsed !== null && 'detail' in parsed) {
      const detail = parsed.detail
      if (typeof detail === 'string') return detail
      if (Array.isArray(detail)) {
        const parts = detail.map((d: unknown) =>
          isValidationError(d) ? `${d.loc.join('.')}: ${d.msg}` : JSON.stringify(d),
        )
        if (parts.length) return parts.join('; ')
      }
    }
  } catch {
    // Not JSON: fall through.
  }
  const text = body.trim()
  return text && text.length < 300 ? text : `HTTP ${status} ${statusText}`.trim()
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  return requestJson<T>(path, { signal })
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  return requestJson<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

async function requestJson<T>(path: string, init: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${API_URL}${path}`, init)
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError(0, `Could not reach the server at ${API_URL}.`)
  }
  if (!res.ok) {
    throw new ApiError(res.status, errorMessage(res.status, res.statusText, await res.text()))
  }
  return (await res.json()) as T
}

export const listImports = (signal?: AbortSignal) => getJson<ImportDetail[]>('/api/imports', signal)

const importPath = (id: string) => `/api/imports/${encodeURIComponent(id)}`

export const getImport = (id: string, signal?: AbortSignal) =>
  getJson<ImportDetail>(importPath(id), signal)
export const getActivities = (id: string, signal?: AbortSignal) =>
  getJson<Activity[]>(`${importPath(id)}/activities`, signal)
export const getWbs = (id: string, signal?: AbortSignal) =>
  getJson<WbsNode[]>(`${importPath(id)}/wbs`, signal)
export const getRelationships = (id: string, signal?: AbortSignal) =>
  getJson<Relationship[]>(`${importPath(id)}/relationships`, signal)
export const getCalendars = (id: string, signal?: AbortSignal) =>
  getJson<Calendar[]>(`${importPath(id)}/calendars`, signal)

export const getVariance = (id: string, signal?: AbortSignal) =>
  getJson<VarianceResult>(`${importPath(id)}/variance`, signal)
export const getProjectSuggestions = (id: string, signal?: AbortSignal) =>
  getJson<ProjectSuggestions>(`${importPath(id)}/project-suggestions`, signal)

const projectPath = (id: string) => `/api/projects/${encodeURIComponent(id)}`

export const listProjects = (signal?: AbortSignal) => getJson<Project[]>('/api/projects', signal)
export const getProject = (id: string, signal?: AbortSignal) => getJson<Project>(projectPath(id), signal)
export const createProject = (req: CreateProjectRequest) => postJson<Project>('/api/projects', req)
export const addVersion = (projectId: string, req: AddVersionRequest) =>
  postJson<VersionAdded>(`${projectPath(projectId)}/versions`, req)
/** Version `number` against the version before it. */
export const compareVersion = (projectId: string, number: number, signal?: AbortSignal) =>
  getJson<CompareResult>(`${projectPath(projectId)}/versions/${number}/compare`, signal)
/** Any two imports. */
export const compareImports = (fromId: string, toId: string, signal?: AbortSignal) =>
  getJson<CompareResult>(
    `/api/compare?from=${encodeURIComponent(fromId)}&to=${encodeURIComponent(toId)}`,
    signal,
  )

/**
 * Uploads a schedule file. Uses XMLHttpRequest because fetch cannot report upload progress.
 * `onProgress` receives 0..1, or null when the total size is unknown.
 */
export function uploadSchedule(
  file: File,
  onProgress: (fraction: number | null) => void,
): Promise<ImportDetail> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_URL}/api/import`)
    xhr.upload.onprogress = (ev) => onProgress(ev.lengthComputable ? ev.loaded / ev.total : null)
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as ImportDetail)
        } catch {
          reject(new ApiError(xhr.status, 'The server sent a response that is not valid JSON.'))
        }
      } else {
        reject(new ApiError(xhr.status, errorMessage(xhr.status, xhr.statusText, xhr.responseText)))
      }
    }
    xhr.onerror = () => reject(new ApiError(0, `Could not reach the server at ${API_URL}.`))
    xhr.onabort = () => reject(new ApiError(0, 'The upload was cancelled.'))
    const form = new FormData()
    form.append('file', file)
    xhr.send(form)
  })
}

/** One summary per project (its latest version). Imports in no project are not included. */
export const getPortfolio = (signal?: AbortSignal) => getJson<PortfolioItem[]>('/api/dashboard', signal)
/** Full dashboard of one project version; `version` null = the latest. 404 for an unknown project or version. */
export const getProjectDashboard = (projectId: string, version: number | null, signal?: AbortSignal) =>
  getJson<ProjectDashboard>(
    `${projectPath(projectId)}/dashboard${version != null ? `?version=${encodeURIComponent(String(version))}` : ''}`,
    signal,
  )
