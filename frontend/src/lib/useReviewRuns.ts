// "Draft AI review" runs: POST /api/reviews/schedule, then poll GET /api/runs/{id} until the run is
// done or failed. Kept in App (not in the Schedule page) so a run keeps being followed when the user
// switches sections. One entry per project version.
import { useCallback, useEffect, useRef, useState } from 'react'
import type { DraftStatus } from '../types/gateway'
import { getRun, requestScheduleReview } from '../api/gateway'
import { actionErrorText } from './gatewayText'

const POLL_MS = 2000
/** Stop polling after this long; the user can check again. */
const GIVE_UP_MS = 5 * 60 * 1000

export type ReviewRunState =
  | { phase: 'requesting' }
  | { phase: 'running'; runId: number }
  | { phase: 'done'; runId: number; draftId: number | null; draftStatus: DraftStatus | null }
  /** The run ended as failed; `error` is the gateway's. */
  | { phase: 'failed'; runId: number; error: string }
  /** The request or a poll did not get an answer (refused, unreachable, still running too long). */
  | { phase: 'error'; runId: number | null; message: string }

export interface ReviewRunEntry {
  /** Who requested it; polling uses the same user. */
  userId: string
  state: ReviewRunState
}

export const reviewKey = (projectId: string, version: number) => `${projectId}:${version}`

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

export function useReviewRuns(onDraftReady: (draftId: number) => void) {
  const [runs, setRuns] = useState<Record<string, ReviewRunEntry>>({})
  // Keys with a request or poll in flight, so a second click doesn't start a second loop.
  const busy = useRef(new Set<string>())
  const onReady = useRef(onDraftReady)
  useEffect(() => {
    onReady.current = onDraftReady
  })

  const put = useCallback((key: string, userId: string, state: ReviewRunState) => {
    setRuns((r) => ({ ...r, [key]: { userId, state } }))
  }, [])

  /** Polls until the run ends. The caller has already added `key` to `busy`. */
  const follow = useCallback(
    async (key: string, userId: string, runId: number) => {
      const started = Date.now()
      try {
        for (;;) {
          let run
          try {
            run = await getRun(userId, runId)
          } catch (err) {
            put(key, userId, { phase: 'error', runId, message: actionErrorText(`Could not check run ${runId}`, err) })
            return
          }
          if (run.status === 'failed') {
            put(key, userId, { phase: 'failed', runId, error: run.error ?? 'The gateway gave no error message.' })
            return
          }
          if (run.status !== 'running') {
            put(key, userId, { phase: 'done', runId, draftId: run.draft_id, draftStatus: run.draft_status })
            if (run.draft_id != null) onReady.current(run.draft_id)
            return
          }
          put(key, userId, { phase: 'running', runId })
          if (Date.now() - started > GIVE_UP_MS) {
            put(key, userId, {
              phase: 'error',
              runId,
              message: `Run ${runId} is still running after 5 minutes. Check again later.`,
            })
            return
          }
          await sleep(POLL_MS)
        }
      } finally {
        busy.current.delete(key)
      }
    },
    [put],
  )

  const start = useCallback(
    async (projectId: string, version: number, userId: string) => {
      const key = reviewKey(projectId, version)
      if (busy.current.has(key)) return
      busy.current.add(key)
      put(key, userId, { phase: 'requesting' })
      let runId: number
      try {
        runId = (await requestScheduleReview(userId, projectId, version)).run_id
      } catch (err) {
        busy.current.delete(key)
        put(key, userId, { phase: 'error', runId: null, message: actionErrorText('Could not start the AI review', err) })
        return
      }
      put(key, userId, { phase: 'running', runId })
      await follow(key, userId, runId)
    },
    [follow, put],
  )

  /** Polls an existing run again (after a lost connection or the 5-minute limit). */
  const checkAgain = useCallback(
    (key: string, userId: string, runId: number) => {
      if (busy.current.has(key)) return
      busy.current.add(key)
      put(key, userId, { phase: 'running', runId })
      void follow(key, userId, runId)
    },
    [follow, put],
  )

  return { runs, start, checkAgain }
}
