import { useRef } from 'react'
import { DEMO_USERS, type DemoUserId } from '../lib/demoUser'

interface Props {
  user: DemoUserId
  onChange: (id: DemoUserId) => void
}

/**
 * "Sign in as" for the demo, at the bottom of the sidebar. DEMO ONLY: no login; the choice is sent to
 * the AI gateway as X-User-Id. Below the lg breakpoint only the user's initial shows.
 */
export default function UserPicker({ user, onChange }: Props) {
  const ref = useRef<HTMLDetailsElement>(null)
  const current = DEMO_USERS.find((u) => u.id === user) ?? DEMO_USERS[0]
  return (
    <details ref={ref} className="relative" data-testid="user-picker">
      <summary
        className="flex cursor-pointer list-none items-center justify-center gap-2 rounded px-2.5 py-2 text-slate-300 hover:bg-slate-800 hover:text-white lg:justify-start [&::-webkit-details-marker]:hidden"
        title={`Sign in as (demo only): ${current.label} (${user})`}
        aria-label={`Sign in as (demo only). Current user: ${current.label}`}
      >
        <span
          className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-slate-600 text-xs font-semibold text-white uppercase"
          aria-hidden="true"
        >
          {current.initial}
        </span>
        <span className="hidden min-w-0 lg:block" aria-hidden="true">
          <span className="block text-[11px] leading-tight text-slate-400">Sign in as (demo only)</span>
          <span className="block truncate text-sm leading-tight text-white" data-testid="current-user" data-user={user}>
            {current.label}
          </span>
        </span>
      </summary>
      <div
        className="absolute bottom-0 left-full z-50 ml-2 w-64 rounded border border-slate-200 bg-white p-3 text-sm text-slate-800 shadow-lg"
        role="group"
        aria-label="Sign in as"
      >
        <p className="font-semibold">Sign in as</p>
        <p className="mt-0.5 text-xs text-amber-800">
          Demo only: there is no login. The AI gateway trusts whichever user is chosen here.
        </p>
        <ul className="mt-2 space-y-1">
          {DEMO_USERS.map((u) => (
            <li key={u.id}>
              <button
                type="button"
                aria-pressed={u.id === user}
                onClick={() => {
                  onChange(u.id)
                  if (ref.current) ref.current.open = false
                }}
                className={`flex w-full items-center justify-between rounded px-2 py-1.5 text-left hover:bg-slate-100 ${
                  u.id === user ? 'bg-slate-100 font-medium' : ''
                }`}
                data-testid={`user-option-${u.id}`}
              >
                <span>{u.label}</span>
                <span className="text-xs text-slate-500">{u.id}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </details>
  )
}
