// The demo "Sign in as" choice. DEMO ONLY: there is no login. The chosen id is sent to the AI
// gateway as X-User-Id and the gateway trusts it. It is kept in localStorage between visits.
import { useCallback, useState } from 'react'

/** The demo users offered in "Sign in as", with the names the client uses for them. */
export const DEMO_USERS = [
  { id: 'demo-officer', label: 'Project Manager', initial: 'P' },
  { id: 'demo-manager', label: 'Management', initial: 'M' },
  { id: 'demo-contractor', label: 'Contractor', initial: 'C' },
] as const

export type DemoUserId = (typeof DEMO_USERS)[number]['id']

const STORAGE_KEY = 'sarawak-water.demo-user'

const isDemoUser = (value: unknown): value is DemoUserId => DEMO_USERS.some((u) => u.id === value)

function storedUser(): DemoUserId {
  try {
    const value = localStorage.getItem(STORAGE_KEY)
    if (isDemoUser(value)) return value
  } catch {
    // Storage blocked: fall back to the default.
  }
  return 'demo-officer'
}

export function useDemoUser(): [DemoUserId, (id: DemoUserId) => void] {
  const [user, setUser] = useState<DemoUserId>(storedUser)
  const choose = useCallback((id: DemoUserId) => {
    setUser(id)
    try {
      localStorage.setItem(STORAGE_KEY, id)
    } catch {
      // Not remembered; the choice still applies until the page is reloaded.
    }
  }, [])
  return [user, choose]
}
