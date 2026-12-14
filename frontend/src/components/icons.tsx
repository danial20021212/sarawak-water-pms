// Small inline SVG icons for the sidebar (24 × 24 grid, stroke only). Decorative: the button
// that holds one carries the accessible name.

const svgProps = {
  width: 20,
  height: 20,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  'aria-hidden': true,
  focusable: false,
}

/** Four tiles: a dashboard. */
export function DashboardIcon() {
  return (
    <svg {...svgProps}>
      <rect x="3" y="3" width="8" height="10" rx="1.5" />
      <rect x="13" y="3" width="8" height="6" rx="1.5" />
      <rect x="13" y="11" width="8" height="10" rx="1.5" />
      <rect x="3" y="15" width="8" height="6" rx="1.5" />
    </svg>
  )
}

/** A clipboard with a tick: approvals. */
export function ApprovalsIcon() {
  return (
    <svg {...svgProps}>
      <rect x="5" y="4" width="14" height="17" rx="2" />
      <path d="M9 4V3h6v1" />
      <path d="M9 13l2 2 4-4" />
    </svg>
  )
}

/** Staggered bars: a Gantt schedule. */
export function ScheduleIcon() {
  return (
    <svg {...svgProps}>
      <path d="M3 4v16h18" />
      <rect x="6" y="6" width="7" height="3" rx="1" />
      <rect x="10" y="11" width="8" height="3" rx="1" />
      <rect x="8" y="16" width="5" height="2.5" rx="1" />
    </svg>
  )
}
