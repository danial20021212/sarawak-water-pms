import { useState } from 'react'
import type { ImportDetail } from './types/api'
import DashboardPage, { type DashboardSelection } from './pages/DashboardPage'
import SchedulePage, { type ScheduleTab } from './pages/SchedulePage'
import PlaceImportDialog from './components/PlaceImportDialog'
import Sidebar, { type SidebarItem } from './components/Sidebar'
import { DashboardIcon, ScheduleIcon } from './components/icons'
import { useWorkspace } from './lib/useWorkspace'

type Section = 'dashboard' | 'schedule'

export default function App() {
  const [section, setSection] = useState<Section>('dashboard')
  // Kept here (not in the pages) so nothing is lost when you switch sections.
  const [scheduleTab, setScheduleTab] = useState<ScheduleTab>('gantt')
  const [dashboard, setDashboard] = useState<DashboardSelection>({ projectId: null, version: null })
  const [placing, setPlacing] = useState<ImportDetail | null>(null)
  const ws = useWorkspace()

  // The main navigation. A new section (e.g. progress, financial) is one more entry here.
  const sections: SidebarItem<Section>[] = [
    {
      id: 'dashboard',
      label: 'Dashboard',
      icon: DashboardIcon,
      render: () => (
        <DashboardPage
          selection={dashboard}
          onSelectionChange={setDashboard}
          onOpenTab={(target, importId) => {
            // Same mechanism as the schedule picker: select the import, then show the view.
            ws.selectImport(importId)
            setScheduleTab(target)
            setSection('schedule')
          }}
        />
      ),
    },
    {
      id: 'schedule',
      label: 'Schedule',
      icon: ScheduleIcon,
      render: () => <SchedulePage ws={ws} tab={scheduleTab} onTab={setScheduleTab} onPlace={setPlacing} />,
    },
  ]
  const active = sections.find((s) => s.id === section) ?? sections[0]

  return (
    <div className="flex h-screen bg-white text-slate-900">
      <Sidebar items={sections} active={active.id} onSelect={setSection} />
      <main className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="min-h-0 flex-1">{active.render()}</div>
      </main>

      {placing && (
        <PlaceImportDialog
          key={placing.id}
          detail={placing}
          projects={ws.projects}
          placements={ws.placements}
          onChanged={ws.refreshProjects}
          onClose={() => setPlacing(null)}
        />
      )}
    </div>
  )
}
