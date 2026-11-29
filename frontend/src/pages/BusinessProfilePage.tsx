import { Building2, CheckCircle2, Mail, ShieldCheck, UserCircle2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'

import { useAuth } from '../auth/useAuth'
import { BusinessAppShell } from '../components/BusinessAppShell'
import { Button } from '../components/ui/button'
import {
  formatPadCount,
  getWorkspaceSummaryWithFallback,
  updateBusinessProfile,
  type WorkspaceTotals,
} from '../services/api/businessWorkspace'
import { getSupabaseClient } from '../services/supabase'

export function BusinessProfilePage() {
  const { profile, user, refreshProfile } = useAuth()
  const [displayName, setDisplayName] = useState(profile?.display_name ?? '')
  const [organization, setOrganization] = useState(
    String((user?.user_metadata?.organization as string | undefined) ?? ''),
  )
  const [jobTitle, setJobTitle] = useState(
    String((user?.user_metadata?.job_title as string | undefined) ?? ''),
  )
  const [totals, setTotals] = useState<WorkspaceTotals | null>(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  useEffect(() => {
    setDisplayName(profile?.display_name ?? '')
  }, [profile?.display_name])

  useEffect(() => {
    let active = true
    void getWorkspaceSummaryWithFallback()
      .then((summary) => {
        if (active) setTotals(summary.totals)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!displayName.trim() || saving) return
    setSaving(true)
    setError(null)
    setSuccess(null)
    try {
      await updateBusinessProfile(displayName.trim())
      await getSupabaseClient().auth.updateUser({
        data: {
          display_name: displayName.trim(),
          organization: organization.trim(),
          job_title: jobTitle.trim(),
        },
      })
      if (refreshProfile) {
        await refreshProfile()
      }
      setSuccess('Business profile updated.')
    } catch (err) {
      console.error('Unable to update business profile.', err)
      setError('Could not save your profile right now. Please try again.')
    } finally {
      setSaving(false)
    }
  }

  const initials = (displayName || profile?.display_name || 'BU')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase() || 'BU'

  return (
    <BusinessAppShell>
      <main className="business-shell">
        <section className="business-content" aria-labelledby="profile-page-title">
          <header className="biz-v2-header">
            <div className="biz-v2-header-copy">
              <div className="biz-eyebrow">Account</div>
              <h1 id="profile-page-title">Business Profile</h1>
              <p className="biz-sub">
                Manage your business identity and organization context used across SkillUp workspaces.
              </p>
            </div>
          </header>

          <div className="biz-v2-profile-grid">
            <article className="biz-v2-panel biz-v2-profile-summary">
              <div className="biz-v2-profile-avatar">{initials}</div>
              <h2>{profile?.display_name || 'Business User'}</h2>
              <p className="business-muted">{jobTitle || 'Business Project Owner'}</p>
              <div className="biz-v2-profile-meta">
                <div>
                  <Mail size={15} aria-hidden="true" />
                  <span>{profile?.email ?? user?.email ?? '—'}</span>
                </div>
                <div>
                  <ShieldCheck size={15} aria-hidden="true" />
                  <span>Role: {(profile?.role ?? 'business').toUpperCase()}</span>
                </div>
                {organization && (
                  <div>
                    <Building2 size={15} aria-hidden="true" />
                    <span>{organization}</span>
                  </div>
                )}
              </div>
              {totals && (
                <div className="biz-v2-profile-stats">
                  <div>
                    <strong>{formatPadCount(totals.total)}</strong>
                    <span>Projects</span>
                  </div>
                  <div>
                    <strong>{formatPadCount(totals.published)}</strong>
                    <span>Published</span>
                  </div>
                  <div>
                    <strong>{formatPadCount(totals.drafts)}</strong>
                    <span>Drafts</span>
                  </div>
                </div>
              )}
            </article>

            <form className="biz-v2-panel biz-v2-profile-form" onSubmit={(event) => void handleSave(event)}>
              <div className="biz-v2-panel-head">
                <span className="biz-v2-domain-icon"><UserCircle2 size={18} /></span>
                <div>
                  <h2>Profile Details</h2>
                  <p>Changes appear immediately in your dashboard greeting and project ownership records.</p>
                </div>
              </div>

              {error && <p className="business-error-message" role="alert">{error}</p>}
              {success && (
                <p className="biz-v2-success-banner" role="status">
                  <CheckCircle2 size={16} aria-hidden="true" />
                  <span>{success}</span>
                </p>
              )}

              <label>
                Display name
                <input
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  placeholder="Business User"
                  required
                  maxLength={120}
                />
              </label>

              <label>
                Email address
                <input value={profile?.email ?? user?.email ?? ''} disabled />
              </label>

              <div className="biz-v2-form-grid">
                <label>
                  Organization / Company
                  <input
                    value={organization}
                    onChange={(event) => setOrganization(event.target.value)}
                    placeholder="e.g. Acme Analytics"
                    maxLength={120}
                  />
                </label>
                <label>
                  Role / Title
                  <input
                    value={jobTitle}
                    onChange={(event) => setJobTitle(event.target.value)}
                    placeholder="e.g. L&D Program Lead"
                    maxLength={120}
                  />
                </label>
              </div>

              <div className="biz-v2-form-actions">
                <Button className="biz-v2-create-btn" type="submit" disabled={saving || !displayName.trim()}>
                  {saving ? 'Saving…' : 'Save Profile'}
                </Button>
              </div>
            </form>
          </div>
        </section>
      </main>
    </BusinessAppShell>
  )
}
