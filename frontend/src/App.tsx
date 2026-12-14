import { useCallback, useEffect, useRef, useState } from 'react'
import type { ImportDetail } from './types/api'
import DashboardPage, { type DashboardSelection } from './pages/DashboardPage'
import SchedulePage, { type ScheduleTab } from './pages/SchedulePage'
import ApprovalsPage from './pages/ApprovalsPage'
import PlaceImportDialog from './components/PlaceImportDialog'
import Sidebar, { type SidebarItem } from './components/Sidebar'
import UserPicker from './components/UserPicker'
import AiReviewButton from './components/AiReviewButton'
import { ApprovalsIcon, DashboardIcon, ScheduleIcon } from './components/icons'
import { useWorkspace } from './lib/useWorkspace'
import { useDemoUser } from './lib/demoUser'
import { reviewKey, useReviewRuns } from './lib/useReviewRuns'

type Section = 'dashboard' | 'schedule' | 'approvals'

export default function App() {
  const [section, setSection] = useState<Section>('dashboard')
  // Kept here (not in the pages) so nothing is lost when you switch sections.
  const [scheduleTab, setScheduleTab] = useState<ScheduleTab>('gantt')
  const [dashboard, setDashboard] = useState<DashboardSelection>({ projectId: null, version: null })
  const [placing, setPlacing] = useState<ImportDetail | null>(null)
  const [draftId, setDraftId] = useState<number | null>(null)
  const [user, setUser] = useDemoUser()
  const ws = useWorkspace()

  const openDraft = useCallback((id: number) => {
    setDraftId(id)
    setSection('approvals')
  }, [])

  // A finished review opens its draft, unless the user has moved to another section meanwhile
  // (the Schedule page then offers "Open draft").
  const sectionRef = useRef(section)
  useEffect(() => {
    sectionRef.current = section
  })
  const reviews = useReviewRuns((id) => {
    if (sectionRef.current === 'schedule') openDraft(id)
  })

  const placement = ws.placement
  const runKey = placement ? reviewKey(placement.project.id, placement.version.number) : null
  const runEntry = runKey ? reviews.runs[runKey] : undefined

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
      render: () => (
        <SchedulePage
          ws={ws}
          tab={scheduleTab}
          onTab={setScheduleTab}
          onPlace={setPlacing}
          actions={
            <AiReviewButton
              placement={placement}
              entry={runEntry}
              onStart={() => placement && void reviews.start(placement.project.id, placement.version.number, user)}
              onOpenDraft={openDraft}
              onCheckAgain={(runId) => runKey && runEntry && reviews.checkAgain(runKey, runEntry.userId, runId)}
            />
          }
        />
      ),
    },
    {
      id: 'approvals',
      label: 'Approvals',
      icon: ApprovalsIcon,
      render: () => <ApprovalsPage userId={user} projects={ws.projects} selectedId={draftId} onSelect={setDraftId} />,
    },
  ]
  const active = sections.find((s) => s.id === section) ?? sections[0]

  return (
    <div className="flex h-screen bg-white text-slate-900">
      <Sidebar
        items={sections}
        active={active.id}
        onSelect={setSection}
        footer={<UserPicker user={user} onChange={setUser} />}
      />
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
