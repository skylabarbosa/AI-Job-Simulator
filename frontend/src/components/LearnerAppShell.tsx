import {
  BarChart3,
  Bell,
  CircleHelp,
  Folder,
  LayoutGrid,
  LogOut,
  Sparkles,
} from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'

import { useAuth } from '../auth/useAuth'
import { getLearnerProgress, type LearnerRecentActivity } from '../services/api/learner'
import { Button } from './ui/button'

interface LearnerAppShellProps {
  children?: ReactNode
}

export const learnerNavItems = [
  { label: 'Dashboard', to: '/app', icon: LayoutGrid },
  { label: 'Projects', to: '/learner/projects', icon: Folder },
  { label: 'My Progress', to: '/learner/progress', icon: BarChart3 },
  { label: 'Skills', to: '/learner/skills', icon: Sparkles },
]

function getInitials(name: string): string {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0])
      .join('')
      .toUpperCase() || 'LR'
  )
}

function isNavItemActive(to: string, pathname: string, hash: string): boolean {
  if (to === '/app') {
    return pathname === '/app' && !hash
  }
  return pathname.startsWith(to)
}

export function LearnerAppShell({ children }: LearnerAppShellProps) {
  const { profile, signOut } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [notifOpen, setNotifOpen] = useState(false)
  const [recentActivity, setRecentActivity] = useState<LearnerRecentActivity[]>([])
  const notifRef = useRef<HTMLDivElement>(null)
  const sidebarBellRef = useRef<HTMLButtonElement>(null)

  const isWorkspace = location.pathname.includes('/tasks/') && location.pathname.endsWith('/workspace')
  const displayName = profile?.display_name ?? 'Learner'
  const initials = getInitials(displayName)
  const activeNavLabel = isWorkspace
    ? 'Task workspace'
    : learnerNavItems.find(({ to }) => isNavItemActive(to, location.pathname, location.hash))?.label ?? 'Learner space'

  useEffect(() => {
    if (!notifOpen) return
    let active = true
    void getLearnerProgress()
      .then((data) => {
        if (!active) return
        setRecentActivity(data.recent_activity.slice(0, 5))
      })
      .catch(() => {
        if (active) setRecentActivity([])
      })
    return () => {
      active = false
    }
  }, [notifOpen])

  useEffect(() => {
    if (!notifOpen) return
    const handleOutside = (event: MouseEvent) => {
      const target = event.target as Node
      const insideTopbar = notifRef.current?.contains(target)
      const insideSidebarBell = sidebarBellRef.current?.contains(target)
      if (!insideTopbar && !insideSidebarBell) {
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

  const renderNavItems = (className: string) => learnerNavItems.map(({ label, to, icon: Icon }) => {
    const isActive = isNavItemActive(to, location.pathname, location.hash)
    return (
      <Link
        className={`${className}${isActive ? ' learner-nav-link-active' : ''}`}
        to={to}
        key={to}
        title={label}
        aria-current={isActive ? 'page' : undefined}
      >
        <span className="learner-nav-icon"><Icon size={17} aria-hidden="true" /></span>
        <span>{label}</span>
      </Link>
    )
  })

  return (
    <div className="learner-app-shell">
      <a className="ui-skip-link" href="#main-content">Skip to content</a>

      {/* ── Sidebar ── */}
      <aside className="learner-sidebar" aria-label="Learner sidebar">
        {/* Brand */}
        <div className="learner-sidebar-head">
          <Link className="learner-brand" to="/app" aria-label="SkillUp dashboard">
            <img
              className="learner-brand-mark"
              src="/assets/brand/skillup-mark.png"
              alt=""
              aria-hidden="true"
            />
            <span className="learner-brand-wordmark">SkillUp</span>
            <span className="learner-brand-badge">LEARNER</span>
          </Link>
          <button
            ref={sidebarBellRef}
            className="learner-notifications"
            type="button"
            aria-label="Toggle notifications"
            aria-expanded={notifOpen}
            onClick={() => setNotifOpen((open) => !open)}
          >
            <Bell size={15} aria-hidden="true" />
          </button>
        </div>

        {/* Nav */}
        <nav className="learner-nav" aria-label="Learner navigation">
          <div className="learner-nav-section-label">MAIN</div>
          {renderNavItems('learner-nav-link')}

          <div className="learner-nav-divider" aria-hidden="true" />

          <div className="learner-nav-section-label">SUPPORT</div>
          <a className="learner-nav-link" href="mailto:support@skillup.example">
            <span className="learner-nav-icon"><CircleHelp size={17} aria-hidden="true" /></span>
            <span>Help &amp; Support</span>
          </a>
        </nav>

        {/* Footer */}
        <div className="learner-sidebar-footer">
          <Button
            className="learner-signout-pill"
            variant="ghost"
            size="sm"
            onClick={handleSignOut}
            aria-label="Sign out"
          >
            <LogOut size={16} aria-hidden="true" />
            <span>Sign out</span>
          </Button>
          <div className="learner-profile" aria-label={`${displayName}, learner`}>
            <span className="learner-avatar" aria-hidden="true">{initials}</span>
            <span className="learner-profile-copy">
              <strong>{displayName}</strong>
              <small>LEARNER</small>
            </span>
          </div>
        </div>
      </aside>

      {/* ── Mobile header ── */}
      <header className="learner-mobile-header">
        <Link className="learner-brand" to="/app" aria-label="SkillUp dashboard">
          <img
            className="learner-brand-mark"
            src="/assets/brand/skillup-mark.png"
            alt=""
            aria-hidden="true"
          />
          <span className="learner-brand-wordmark">SkillUp</span>
        </Link>
        <span className="learner-mobile-context" aria-current="page">{activeNavLabel}</span>
        <div className="learner-profile" aria-label={`${displayName}, learner`}>
          <span className="learner-avatar" aria-hidden="true">{initials}</span>
        </div>
      </header>

      {/* ── Bottom nav (mobile) ── */}
      <nav
        className={`learner-bottom-nav${isWorkspace ? ' learner-bottom-nav-hidden' : ''}`}
        aria-label="Mobile learner navigation"
        aria-hidden={isWorkspace}
      >
        {renderNavItems('learner-bottom-nav-link')}
      </nav>

      {/* ── Main content ── */}
      <div className="learner-main" id="main-content" tabIndex={-1}>
        <div className="learner-main-topbar">
          <div className="learner-topbar-actions" ref={notifRef}>
            <div className="learner-notif-wrapper">
              <button
                type="button"
                className="learner-topbar-icon-btn"
                aria-label="Recent learning notifications"
                aria-expanded={notifOpen}
                onClick={() => setNotifOpen((open) => !open)}
              >
                <Bell size={17} aria-hidden="true" />
              </button>
              {notifOpen && (
                <div className="learner-notif-popover" role="dialog" aria-label="Recent activity notifications">
                  <div className="learner-notif-header">
                    <strong>Recent Activity</strong>
                    <Link to="/learner/progress" onClick={() => setNotifOpen(false)}>
                      View details
                    </Link>
                  </div>
                  {recentActivity.length === 0 ? (
                    <p className="learner-notif-empty">No recent task notifications yet.</p>
                  ) : (
                    <ul className="learner-notif-list">
                      {recentActivity.map((item, idx) => (
                        <li key={`${item.task_id ?? item.project_id ?? 'act'}-${idx}`}>
                          <Link
                            to={item.project_id ? `/learner/projects/${item.project_id}` : '/learner/progress'}
                            onClick={() => setNotifOpen(false)}
                          >
                            <span className="learner-notif-badge">{item.status || 'Activity'}</span>
                            <strong>{item.task_title ?? 'Task update'}</strong>
                            <small>{item.project_name ?? 'Project'}</small>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
            <Link
              className="learner-topbar-avatar"
              to="/learner/progress"
              aria-label={`Progress profile for ${displayName}`}
              title={displayName}
            >
              {initials}
            </Link>
          </div>
        </div>
        {children ?? <Outlet />}
      </div>
    </div>
  )
}
