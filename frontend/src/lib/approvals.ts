// Approval state of project versions, from the AI gateway (GET /api/projects/{id}/approvals).
//
// Entry shape from ai-gateway/app/approvals.py (step 4):
//   {version, status, reason, decided_by_name, decided_role, decided_at, can_decide}
// The route in main.py was not written yet when this was, so readApprovals() accepts the list itself
// or an object with `versions` (or `approvals`), and a few obvious aliases. It is the only place that
// reads the raw response. Nothing is derived: a missing value stays null.
import { useEffect, useState } from 'react'
import type { VersionApproval } from '../types/gateway'
import { getProjectApprovals } from '../api/gateway'
import { gatewayErrorText } from './gatewayText'
import { humanize } from './format'

type Obj = Record<string, unknown>
const isObj = (v: unknown): v is Obj => typeof v === 'object' && v !== null && !Array.isArray(v)
const str = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null)
const int = (v: unknown): number | null =>
  typeof v === 'number' && Number.isInteger(v) ? v : typeof v === 'string' && /^\d+$/.test(v) ? Number(v) : null

/** One entry per version; when the gateway lists several for a version, the last one is used. */
export function readApprovals(raw: unknown): Map<number, VersionApproval> {
  const top: Obj = isObj(raw) ? raw : {}
  const list: unknown[] = Array.isArray(raw)
    ? raw
    : Array.isArray(top.versions)
      ? top.versions
      : Array.isArray(top.approvals)
        ? top.approvals
        : []
  const out = new Map<number, VersionApproval>()
  for (const e of list) {
    if (!isObj(e)) continue
    const version = int(e.version) ?? int(e.version_no) ?? int(e.number)
    if (version == null) continue
    const by = e.decided_by ?? e.by ?? e.user
    const byObj = isObj(by) ? by : null
    out.set(version, {
      version,
      status: str(e.status) ?? 'unknown',
      by_name:
        str(e.decided_by_name) ?? str(e.user_name) ?? str(byObj?.name) ?? str(byObj?.user_name) ?? str(by) ?? null,
      by_role: str(e.decided_role) ?? str(e.decided_by_role) ?? str(e.role) ?? str(byObj?.role) ?? null,
      at: str(e.decided_at) ?? str(e.at) ?? str(e.created_at) ?? null,
      reason: str(e.reason) ?? str(e.comment) ?? null,
      can_decide: e.can_decide === true || (e.can_decide == null && top.can_decide === true),
    })
  }
  return out
}

export const APPROVAL_STATUS: Record<string, { label: string; pill: string }> = {
  submitted: { label: 'Submitted', pill: 'bg-blue-100 text-blue-800 ring-blue-300' },
  approved: { label: 'Approved', pill: 'bg-green-100 text-green-800 ring-green-300' },
  rejected: { label: 'Rejected', pill: 'bg-red-100 text-red-800 ring-red-300' },
}

export const approvalStatusInfo = (status: string) =>
  APPROVAL_STATUS[status] ?? { label: humanize(status), pill: 'bg-slate-100 text-slate-700 ring-slate-300' }

/** The client's names for the gateway roles. */
const ROLE_LABELS: Record<string, string> = {
  officer: 'Project Manager',
  manager: 'Management',
  contractor: 'Contractor',
  admin: 'Admin',
}
export const roleLabel = (role: string) => ROLE_LABELS[role] ?? humanize(role)

/** The approval state of every version of one project, for the signed-in demo user. */
export function useProjectApprovals(userId: string, projectId: string | null) {
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState<{ key: string; items?: Map<number, VersionApproval>; error?: string } | null>(null)

  useEffect(() => {
    if (!projectId) return
    const key = `${userId}|${projectId}|${attempt}`
    const ctrl = new AbortController()
    getProjectApprovals(userId, projectId, ctrl.signal)
      .then((raw) => setState({ key, items: readApprovals(raw) }))
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) setState({ key, error: gatewayErrorText(err) })
      })
    return () => ctrl.abort()
  }, [userId, projectId, attempt])

  const key = projectId ? `${userId}|${projectId}|${attempt}` : null
  const same = key != null && state != null && state.key === key
  // While reloading after a decision, the previous result for the same user and project stays shown.
  const sameView = key != null && state != null && state.key.startsWith(`${userId}|${projectId}|`)
  return {
    items: sameView ? state.items : undefined,
    error: same ? state.error : undefined,
    loading: key != null && !same,
    reload: () => setAttempt((n) => n + 1),
  }
}
