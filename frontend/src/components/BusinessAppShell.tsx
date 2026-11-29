import {
  BarChart3,
  Bell,
  FolderKanban,
  Home,
  Layers,
  LogOut,
  Menu,
  MessageSquareText,
  Plus,
  Settings,
  UserCircle2,
  Users,
  X,
} from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'

import { useAuth } from '../auth/useAuth'
import {
  getAgentActivity,
  getWorkspaceSummary,
  type AgentActivityItem,
  type BusinessProjectSummary,
} from '../services/api/businessWorkspace'
import { Button } from './ui/button'

interface NavItem {
  label: string
  to: string
  icon: typeof Home
  match: (pathname: string) => boolean
}

const mainNavItems: NavItem[] = [
  {
    label: 'Dashboard',
    to: '/business/dashboard',
    icon: Home,
    match: (path) => path === '/business/dashboard',
  },
  {
    label: 'Projects',
    to: '/business/projects',
    icon: FolderKanban,
    match: (path) => path === '/business/projects',
  },
  {
    label: 'New Project',
    to: '/business/projects/new',
    icon: Plus,
    match: (path) => path === '/business/projects/new' || path.endsWith('/intake'),
  },
  {
    label: 'Client Agent',
    to: '/business/client-agent',
    icon: MessageSquareText,
    match: (path) => path.startsWith('/business/client-agent'),
  },
  {
    label: 'Agent Activity',
    to: '/business/agent-activity',
    icon: Layers,
    match: (path) => path.startsWith('/business/agent-activity'),
  },
]

const workspaceNavItems: NavItem[] = [
  {
    label: 'Workspace',
    to: '/business/workspace',
    icon: Users,
    match: (path) =>
      path.startsWith('/business/workspace')
      || (/^\/business\/projects\/[^/]+$/.test(path) && path !== '/business/projects/new'),
  },
  {
    label: 'Reports',
    to: '/business/reports',
    icon: BarChart3,
    match: (path) => path.startsWith('/business/reports'),
  },
]

const accountNavItems: NavItem[] = [
  {
    label: 'Business Profile',
    to: '/business/profile',
    icon: UserCircle2,
    match: (path) => path.startsWith('/business/profile'),
  },
  {
    label: 'Settings',
    to: '/business/settings',
    icon: Settings,
    match: (path) => path.startsWith('/business/settings'),
  },
]

function getInitials(name: string | null | undefined): string {
  const parts = (name ?? 'Business User').trim().split(/\s+/).filter(Boolean)
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase()
  }
  return (parts[0] ?? 'BU').slice(0, 2).toUpperCase()
}

function getMobileContext(pathname: string): string {
  if (pathname === '/business/dashboard') return 'Dashboard'
  if (pathname === '/business/projects') return 'Projects'
  if (pathname === '/business/projects/new') return 'New Project'
  if (pathname.endsWith('/intake')) return 'Project Intake'
  if (pathname.startsWith('/business/client-agent')) return 'Client Agent'
  if (pathname.startsWith('/business/agent-activity')) return 'Agent Activity'
  if (pathname.startsWith('/business/workspace')) return 'Workspace'
  if (pathname.startsWith('/business/reports')) return 'Reports'
  if (pathname.startsWith('/business/profile')) return 'Business Profile'
  if (pathname.startsWith('/business/settings')) return 'Settings'
  if (/^\/business\/projects\/[^/]+/.test(pathname)) return 'Project Workspace'
  return 'Business Workspace'
}

export function BusinessAppShell({ children }: { children: ReactNode }) {
  const { profile, signOut } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [awaitingProjects, setAwaitingProjects] = useState<BusinessProjectSummary[]>([])
  const [recentActivity, setRecentActivity] = useState<AgentActivityItem[]>([])
  const notifRef = useRef<HTMLDivElement>(null)

  const displayName = profile?.display_name ?? 'Business User'
  const initials = getInitials(profile?.display_name)
  const mobileContext = getMobileContext(location.pathname)

  useEffect(() => {
    if (!notifOpen) return
    let active = true
    void Promise.allSettled([getWorkspaceSummary(), getAgentActivity(6)]).then(
      ([summaryResult, activityResult]) => {
        if (!active) return
        if (summaryResult.status === 'fulfilled') {
          setAwaitingProjects(
            summaryResult.value.projects.filter((project) => project.awaiting_approval),
          )
        }
        if (activityResult.status === 'fulfilled') {
          setRecentActivity(activityResult.value.items.slice(0, 5))
        }
      },
    )
    return () => {
      active = false
    }
  }, [notifOpen, location.pathname])

  useEffect(() => {
    if (!notifOpen) return
    const handleOutside = (event: MouseEvent) => {
      if (notifRef.current && !notifRef.current.contains(event.target as Node)) {
        setNotifOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [notifOpen])

  const handleSignOut = async () => {
    await signOut()
    navigate('/login', { replace: true })
  }

  const notificationCount = awaitingProjects.length

  const renderGroup = (title: string, items: NavItem[]) => (
    <div className="business-nav-section">
      <p className="business-nav-label">{title}</p>
      {items.map(({ label, to, icon: Icon, match }) => {
        const isActive = match(location.pathname)
        return (
          <Link
            key={to}
            className={`business-nav-link${isActive ? ' business-nav-link-active' : ''}`}
            to={to}
            onClick={() => setMobileMenuOpen(false)}
            aria-current={isActive ? 'page' : undefined}
          >
            <Icon size={16} aria-hidden="true" />
            <span>{label}</span>
          </Link>
        )
      })}
    </div>
  )

  return (
    <div className="business-app-shell">
      <a className="ui-skip-link" href="#main-content">Skip to content</a>

      {mobileMenuOpen && (
        <button
          type="button"
          className="business-mobile-backdrop"
          aria-label="Close navigation menu"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}

      {/* ── Sidebar ── */}
      <aside
        className={`business-sidebar${mobileMenuOpen ? ' business-sidebar-open' : ''}`}
        aria-label="Business navigation"
      >
        <div className="business-sidebar-brand-row">
          <Link
            className="business-brand"
            to="/business/dashboard"
            aria-label="SkillUp Business dashboard"
            onClick={() => setMobileMenuOpen(false)}
          >
            <img
              className="business-brand-mark"
              src="/assets/brand/skillup-mark.png"
              alt=""
              aria-hidden="true"
            />
            <span className="business-brand-wordmark">SkillUp</span>
            <span className="business-brand-badge">BUSINESS</span>
          </Link>
          <button
            type="button"
            className="business-sidebar-close"
            aria-label="Close navigation menu"
            onClick={() => setMobileMenuOpen(false)}
          >
            <X size={18} />
          </button>
        </div>

        <nav className="business-nav" aria-label="Business workspace">
          {renderGroup('MAIN', mainNavItems)}
          {renderGroup('WORKSPACE', workspaceNavItems)}
          {renderGroup('ACCOUNT', accountNavItems)}
        </nav>

        <div className="business-sidebar-footer">
          <Button
            className="business-signout-pill"
            variant="ghost"
            size="sm"
            onClick={handleSignOut}
          >
            <LogOut size={16} aria-hidden="true" />
            <span>Sign out</span>
          </Button>
        </div>
      </aside>

      {/* ── Mobile header ── */}
      <header className="business-mobile-header">
        <button
          type="button"
          className="business-mobile-menu-btn"
          aria-label="Open navigation menu"
          aria-expanded={mobileMenuOpen}
          onClick={() => setMobileMenuOpen((current) => !current)}
        >
          <Menu size={18} />
        </button>
        <Link className="business-brand" to="/business/dashboard" aria-label="SkillUp Business dashboard">
          <img className="business-brand-mark" src="/assets/brand/skillup-mark.png" alt="" />
          <span className="business-brand-wordmark business-brand-wordmark-dark">SkillUp</span>
        </Link>
        <span className="business-mobile-context" aria-current="page">{mobileContext}</span>
        <Link className="business-topbar-avatar" to="/business/profile" title={displayName}>
          {initials}
        </Link>
      </header>

      <div className="business-main" id="main-content" tabIndex={-1}>
        <div className="business-topbar">
          <div className="business-topbar-actions" ref={notifRef}>
            <div className="business-notif-wrapper">
              <button
                type="button"
                className="business-topbar-icon-btn"
                aria-label="Workspace notifications"
                aria-expanded={notifOpen}
                onClick={() => setNotifOpen((open) => !open)}
              >
                <Bell size={18} aria-hidden="true" />
                {notificationCount > 0 && (
                  <span className="business-notif-dot" aria-label={`${notificationCount} pending approvals`}>
                    {notificationCount}
                  </span>
                )}
              </button>
              {notifOpen && (
                <div className="business-notif-popover" role="dialog" aria-label="Notifications">
                  <div className="business-notif-header">
                    <strong>Notifications</strong>
                    <Link to="/business/agent-activity" onClick={() => setNotifOpen(false)}>
                      View all
                    </Link>
                  </div>
                  {awaitingProjects.length === 0 && recentActivity.length === 0 ? (
                    <p className="business-notif-empty">No recent workspace notifications.</p>
                  ) : (
                    <ul className="business-notif-list">
                      {awaitingProjects.map((project) => (
                        <li key={`approve-${project.id}`}>
                          <Link
                            to={`/business/projects/${project.id}#blueprint`}
                            onClick={() => setNotifOpen(false)}
                          >
                            <span className="business-notif-badge">Approval needed</span>
                            <strong>{project.name}</strong>
                            <small>Blueprint v{project.latest_blueprint_version ?? 1} is ready for approval</small>
                          </Link>
                        </li>
                      ))}
                      {recentActivity.slice(0, 4).map((item) => (
                        <li key={item.id}>
                          <Link to={item.link} onClick={() => setNotifOpen(false)}>
                            <span className="business-notif-agent">{item.agent_label}</span>
                            <strong>{item.title}</strong>
                            <small>{item.project_name}</small>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
            <Link
              className="business-topbar-avatar"
              to="/business/profile"
              aria-label={`Business profile for ${displayName}`}
              title={displayName}
            >
              {initials}
            </Link>
          </div>
        </div>
        {children}
      </div>
    </div>
  )
}
