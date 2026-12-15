// AI chat conversations on the Schedule page, one per user and project version. Kept in App so a
// conversation survives closing the panel or switching sections. The gateway writes every answer;
// this only keeps the turns and sends the earlier ones back as `history`.
import { useCallback, useRef, useState } from 'react'
import type { AssistantResponse, ChatHistoryItem } from '../types/gateway'
import { assistantChat } from '../api/gateway'
import { actionErrorText } from './gatewayText'

export interface ChatTurn {
  question: string
  /** When the question was sent (this browser's clock, ISO). */
  askedAt: string
  status: 'loading' | 'done' | 'error'
  response?: AssistantResponse
  error?: string
}

export const chatKey = (userId: string, projectId: string, version: number) => `${userId}|${projectId}|${version}`

/** The gateway accepts at most this many history entries (assistant.MAX_HISTORY) of at most
 * MAX_TEXT characters each. */
const MAX_HISTORY = 20
export const MAX_TEXT = 4000

/** Earlier turns as the gateway's history: questions, and answers that were not blocked; the latest
 * MAX_HISTORY entries. */
function historyOf(turns: ChatTurn[]): ChatHistoryItem[] {
  const all = turns.flatMap((t) => {
    if (t.status !== 'done' || !t.response) return []
    const answer = t.response.blocked ? null : t.response.answer
    return answer
      ? [
          { role: 'user' as const, text: t.question },
          { role: 'assistant' as const, text: answer.slice(0, MAX_TEXT) },
        ]
      : [{ role: 'user' as const, text: t.question }]
  })
  return all.slice(-MAX_HISTORY)
}

export function useChats() {
  const [chats, setChats] = useState<Record<string, ChatTurn[]>>({})
  const latest = useRef(chats)

  const update = useCallback((key: string, fn: (turns: ChatTurn[]) => ChatTurn[]) => {
    setChats((all) => {
      const next = { ...all, [key]: fn(all[key] ?? []) }
      latest.current = next
      return next
    })
  }, [])

  const ask = useCallback(
    async (userId: string, projectId: string, version: number, message: string) => {
      const key = chatKey(userId, projectId, version)
      const before = latest.current[key] ?? []
      if (before.some((t) => t.status === 'loading')) return
      const history = historyOf(before)
      const index = before.length
      update(key, (turns) => [...turns, { question: message, askedAt: new Date().toISOString(), status: 'loading' }])
      const settle = (patch: Partial<ChatTurn>) =>
        update(key, (turns) => turns.map((t, i) => (i === index ? { ...t, ...patch } : t)))
      try {
        const response = await assistantChat(userId, { project_id: projectId, version, message, history, mode: 'ask' })
        settle({ status: 'done', response })
      } catch (err) {
        settle({ status: 'error', error: actionErrorText('No answer', err) })
      }
    },
    [update],
  )

  return { chats, ask }
}
