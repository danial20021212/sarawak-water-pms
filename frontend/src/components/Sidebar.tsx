import type { ComponentType, ReactNode } from 'react'

/** One entry of the main navigation. Adding a section means adding one of these in App. */
export interface SidebarItem<Id extends string = string> {
  id: Id
  label: string
  /** Small inline SVG, decorative. */
  icon: ComponentType
  /** The section's page. */
  render: () => ReactNode
}

interface Props<Id extends string> {
  items: SidebarItem<Id>[]
  active: Id
  onSelect: (id: Id) => void
  /** Shown at the bottom (the demo "Sign in as" picker). */
  footer?: ReactNode
}

/**
 * Full-height main navigation on the left. From the lg breakpoint it shows icon and label;
 * below it only the icon, with the label as tooltip and accessible name.
 */
export default function Sidebar<Id extends string>({ items, active, onSelect, footer }: Props<Id>) {
  return (
    <aside className="flex h-full w-14 shrink-0 flex-col bg-slate-900 lg:w-56" data-testid="sidebar">
      <div className="flex h-12 items-center px-4" title="Project Schedules">
        <span className="hidden text-sm font-semibold text-white lg:inline">Project Schedules</span>
        <span className="text-sm font-semibold text-white lg:hidden" aria-hidden="true">
          PS
        </span>
      </div>
      <nav aria-label="Main" className="flex flex-col gap-1 px-2">
        {items.map((item) => {
          const current = item.id === active
          const Icon = item.icon
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelect(item.id)}
              aria-current={current ? 'page' : undefined}
              aria-label={item.label}
              title={item.label}
              data-testid={`nav-${item.id}`}
              className={`flex items-center justify-center gap-3 rounded px-2.5 py-2 text-sm lg:justify-start ${
                current ? 'bg-slate-700 font-medium text-white' : 'text-slate-300 hover:bg-slate-800 hover:text-white'
              }`}
            >
              <Icon />
              <span className="hidden lg:inline" aria-hidden="true">
                {item.label}
              </span>
            </button>
          )
        })}
      </nav>
      {footer && <div className="mt-auto border-t border-slate-800 px-2 py-2">{footer}</div>}
    </aside>
  )
}
