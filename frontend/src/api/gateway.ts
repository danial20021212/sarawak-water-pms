// Every call to the AI gateway (a second API, separate from the schedule backend).
// DEMO ONLY: the user is sent as the X-User-Id header; the gateway has no real login.
// A gateway that is down only affects the AI screens: nothing else in the app calls this file.
import type {
  AssistantRequest,
  AssistantResponse,
  Draft,
  DraftEdit,
  DraftStatus,
  DraftSummary,
  ReviewAccepted,
  Run,
} from '../types/gateway'
import { ApiError, errorMessage } from './client'

export const GATEWAY_URL = (import.meta.env.VITE_GATEWAY_URL || 'http://localhost:8100').replace(/\/+$/, '')

async function request<T>(userId: string, path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { 'X-User-Id': userId }
  if (init.body != null) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(`${GATEWAY_URL}${path}`, { ...init, headers })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError(0, `Could not reach the AI gateway at ${GATEWAY_URL}.`)
  }
  const body = await res.text()
  if (!res.ok) throw new ApiError(res.status, errorMessage(res.status, res.statusText, body))
  // Some actions may answer without a body.
  return (body.trim() ? JSON.parse(body) : null) as T
}

const post = <T>(userId: string, path: string, body: unknown) =>
  request<T>(userId, path, { method: 'POST', body: JSON.stringify(body) })

const draftPath = (id: number) => `/api/drafts/${encodeURIComponent(String(id))}`

/** Starts a review of `version` against the version before it. Returns at once with the run id. */
export const requestScheduleReview = (userId: string, projectId: string, version: number) =>
  post<ReviewAccepted>(userId, '/api/reviews/schedule', { project_id: projectId, version })

export const getRun = (userId: string, runId: number, signal?: AbortSignal) =>
  request<Run>(userId, `/api/runs/${encodeURIComponent(String(runId))}`, { signal })

/** Drafts of the projects the user may see, newest first. */
export function listDrafts(userId: string, status: DraftStatus | null, signal?: AbortSignal) {
  const query = status ? `?status=${encodeURIComponent(status)}` : ''
  return request<DraftSummary[]>(userId, `/api/drafts${query}`, { signal })
}

export const getDraft = (userId: string, draftId: number, signal?: AbortSignal) =>
  request<Draft>(userId, draftPath(draftId), { signal })

// The actions' responses are not used: the page reloads the draft afterwards.
export async function editDraft(userId: string, draftId: number, edit: DraftEdit): Promise<void> {
  await request<unknown>(userId, draftPath(draftId), { method: 'PUT', body: JSON.stringify(edit) })
}

export async function approveDraft(userId: string, draftId: number, comment: string | null): Promise<void> {
  await post<unknown>(userId, `${draftPath(draftId)}/approve`, comment ? { comment } : {})
}

export async function rejectDraft(userId: string, draftId: number, comment: string): Promise<void> {
  await post<unknown>(userId, `${draftPath(draftId)}/reject`, { comment })
}

// ---------------------------------------------------------------- version approvals and the assistant

const projectPath = (id: string) => `/api/projects/${encodeURIComponent(id)}`

/** Raw response; read with lib/approvals.ts. */
export const getProjectApprovals = (userId: string, projectId: string, signal?: AbortSignal) =>
  request<unknown>(userId, `${projectPath(projectId)}/approvals`, { signal })

export async function approveVersion(userId: string, projectId: string, version: number, comment: string | null) {
  await post<unknown>(userId, `${projectPath(projectId)}/versions/${version}/approve`, comment ? { comment } : {})
}

export async function rejectVersion(userId: string, projectId: string, version: number, reason: string) {
  await post<unknown>(userId, `${projectPath(projectId)}/versions/${version}/reject`, { reason })
}

export const assistantChat = (userId: string, body: AssistantRequest, signal?: AbortSignal) =>
  request<AssistantResponse>(userId, '/api/assistant/chat', { method: 'POST', body: JSON.stringify(body), signal })
