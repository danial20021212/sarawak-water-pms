// Activity names and row numbers for a draft's cited versions, from the schedule backend, so sources
// can follow the app's ID rule (MS Project row numbers as "ID"). Optional: if the schedule backend
// can't answer, sources fall back to the raw activity_id.
import { useEffect, useState } from 'react'
import type { Activity, Project } from '../types/api'
import { getActivities, getImport } from '../api/client'
import type { VersionActivities } from './gatewayText'

export function useSourceActivities(
  projects: Project[],
  projectId: string | null | undefined,
  versions: number[],
): Map<number, VersionActivities> | null {
  const project = projectId ? projects.find((p) => p.id === projectId) : undefined
  // import id per cited version; also the effect's key.
  const wanted = project
    ? versions.flatMap((n) => {
        const v = project.versions.find((x) => x.number === n)
        return v ? [[n, v.import_id] as const] : []
      })
    : []
  const key = wanted.map(([n, id]) => `${n}=${id}`).join(',')
  const [state, setState] = useState<{ key: string; lookup: Map<number, VersionActivities> } | null>(null)

  useEffect(() => {
    if (!key) return
    const ctrl = new AbortController()
    const pairs = key.split(',').map((p) => p.split('=') as [string, string])
    Promise.all(
      pairs.map(async ([n, importId]) => {
        const [detail, activities] = await Promise.all([
          getImport(importId, ctrl.signal),
          getActivities(importId, ctrl.signal),
        ])
        const byActivityId = new Map<string, Activity>()
        for (const a of activities) if (a.activity_id != null) byActivityId.set(a.activity_id, a)
        return [Number(n), { rowNumbers: detail.project.activity_id_source === 'unique_id', byActivityId }] as const
      }),
    )
      .then((entries) => setState({ key, lookup: new Map(entries) }))
      .catch(() => {
        // Not available: sources show the raw activity_id.
      })
    return () => ctrl.abort()
  }, [key])

  return state && state.key === key ? state.lookup : null
}
