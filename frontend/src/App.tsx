import { useState } from 'react'
import type { ImportDetail } from './types/api'
import DashboardPage, { type DashboardSelection } from './pages/DashboardPage'
import SchedulePage, { type ScheduleTab } from './pages/SchedulePage'
import PlaceImportDialog from './components/PlaceImportDialog'
import Sidebar, { type SidebarItem } from './components/Sidebar'
import UserPicker from './components/UserPicker'
import ApprovalBar from './components/ApprovalBar'
import DecisionDialog from './components/DecisionDialog'
import ChatPanel from './components/ChatPanel'
import { DashboardIcon, ScheduleIcon } from './components/icons'
import { useWorkspace } from './lib/useWorkspace'
import { DEMO_USERS, useDemoUser } from './lib/demoUser'
import { useProjectApprovals } from './lib/approvals'
import { chatKey, useChats } from './lib/useChats'

// The Approvals section (ApprovalsPage) and the "Draft AI review" button (AiReviewButton,
// useReviewRuns) are switched off for now; their files are kept.
type Section = 'dashboard' | 'schedule'

export default function App() {
  const [section, setSection] = useState<Section>('dashboard')
  // Kept here (not in the pages) so nothing is lost when you switch sections.
  const [scheduleTab, setScheduleTab] = useState<ScheduleTab>('gantt')
  const [dashboard, setDashboard] = useState<DashboardSelection>({ projectId: null, version: null })
  const [placing, setPlacing] = useState<ImportDetail | null>(null)
  const [chatOpen, setChatOpen] = useState(false)
  const [deciding, setDeciding] = useState<'approve' | 'reject' | null>(null)
  const [user, setUser] = useDemoUser()
  const ws = useWorkspace()
  const chats = useChats()

  const placement = ws.placement
  const projectId = placement?.project.id ?? null
  const version = placement?.version.number ?? null
  const approvals = useProjectApprovals(user, projectId)
  // The AI chat is not offered to the contractor.
  const canChat = user !== 'demo-contractor'
  const userLabel = DEMO_USERS.find((u) => u.id === user)?.label ?? user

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
          versionBar={
            <ApprovalBar
              placement={placement}
              approval={approvals}
              onDecide={setDeciding}
              chat={canChat ? { open: chatOpen, onToggle: () => setChatOpen((o) => !o) } : null}
            />
          }
          sidePanel={
            canChat && chatOpen && projectId && version != null ? (
              <ChatPanel
                key={chatKey(user, projectId, version)}
                projectId={projectId}
                projectName={placement?.project.name ?? null}
                version={version}
                turns={chats.chats[chatKey(user, projectId, version)] ?? []}
                projects={ws.projects}
                onAsk={(message) => void chats.ask(user, projectId, version, message)}
                onClose={() => setChatOpen(false)}
              />
            ) : null
          }
        />
      ),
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

      {deciding && projectId && version != null && (
        <DecisionDialog
          key={`${deciding}|${user}|${projectId}|${version}`}
          mode={deciding}
          userId={user}
          userLabel={userLabel}
          projectId={projectId}
          projectName={placement?.project.name ?? null}
          version={version}
          onClose={() => {
            // Also after a refusal (e.g. 409: someone else decided first), so the bar shows the real status.
            setDeciding(null)
            approvals.reload()
          }}
          onDone={() => {
            setDeciding(null)
            approvals.reload()
          }}
        />
      )}
    </div>
  )
}
