import { Bell, CheckCircle2, KeyRound, Sliders } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { useAuth } from '../auth/useAuth'
import { BusinessAppShell } from '../components/BusinessAppShell'
import { Button } from '../components/ui/button'
import { getSupabaseClient } from '../services/supabase'

interface BusinessPreferences {
  notifyApprovalReady: boolean
  notifyAgentFailures: boolean
  autoOpenClientAgent: boolean
}

const PREFS_STORAGE_KEY = 'skillup.business.preferences'

function loadPreferences(metadata: Record<string, unknown> | undefined): BusinessPreferences {
  const fromMeta = metadata?.business_preferences as Partial<BusinessPreferences> | undefined
  if (fromMeta && typeof fromMeta === 'object') {
    return {
      notifyApprovalReady: fromMeta.notifyApprovalReady ?? true,
      notifyAgentFailures: fromMeta.notifyAgentFailures ?? true,
      autoOpenClientAgent: fromMeta.autoOpenClientAgent ?? false,
    }
  }
  try {
    const raw = window.localStorage.getItem(PREFS_STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<BusinessPreferences>
      return {
        notifyApprovalReady: parsed.notifyApprovalReady ?? true,
        notifyAgentFailures: parsed.notifyAgentFailures ?? true,
        autoOpenClientAgent: parsed.autoOpenClientAgent ?? false,
      }
    }
  } catch {
    // ignore storage errors
  }
  return {
    notifyApprovalReady: true,
    notifyAgentFailures: true,
    autoOpenClientAgent: false,
  }
}

export function BusinessSettingsPage() {
  const { user, signOut } = useAuth()
  const [prefs, setPrefs] = useState<BusinessPreferences>(() =>
    loadPreferences(user?.user_metadata as Record<string, unknown> | undefined),
  )
  const [savingPrefs, setSavingPrefs] = useState(false)
  const [prefsSaved, setPrefsSaved] = useState<string | null>(null)
  const [prefsError, setPrefsError] = useState<string | null>(null)

  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [savingPassword, setSavingPassword] = useState(false)
  const [passwordMessage, setPasswordMessage] = useState<string | null>(null)
  const [passwordError, setPasswordError] = useState<string | null>(null)

  const handleSavePreferences = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setSavingPrefs(true)
    setPrefsError(null)
    setPrefsSaved(null)
    try {
      window.localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(prefs))
      await getSupabaseClient().auth.updateUser({
        data: { business_preferences: prefs },
      })
      setPrefsSaved('Workspace preferences saved.')
    } catch (err) {
      console.error('Unable to save preferences.', err)
      setPrefsError('Saved locally, but could not sync preferences to your account.')
    } finally {
      setSavingPrefs(false)
    }
  }

  const handlePasswordChange = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setPasswordError(null)
    setPasswordMessage(null)
    if (newPassword.length < 8) {
      setPasswordError('Password must be at least 8 characters long.')
      return
    }
    if (newPassword !== confirmPassword) {
      setPasswordError('Passwords do not match.')
      return
    }
    setSavingPassword(true)
    try {
      const { error } = await getSupabaseClient().auth.updateUser({ password: newPassword })
      if (error) throw error
      setNewPassword('')
      setConfirmPassword('')
      setPasswordMessage('Password updated successfully.')
    } catch (err) {
      console.error('Unable to update password.', err)
      setPasswordError(err instanceof Error ? err.message : 'Unable to update password right now.')
    } finally {
      setSavingPassword(false)
    }
  }

  return (
    <BusinessAppShell>
      <main className="business-shell">
        <section className="business-content" aria-labelledby="settings-page-title">
          <header className="biz-v2-header">
            <div className="biz-v2-header-copy">
              <div className="biz-eyebrow">Account &amp; workspace</div>
              <h1 id="settings-page-title">Settings</h1>
              <p className="biz-sub">
                Configure notification preferences, AI workflow defaults, and account security.
              </p>
            </div>
          </header>

          <div className="biz-v2-settings-grid">
            <form className="biz-v2-panel" onSubmit={(event) => void handleSavePreferences(event)}>
              <div className="biz-v2-panel-head">
                <span className="biz-v2-domain-icon"><Bell size={18} /></span>
                <div>
                  <h2>Notifications &amp; Workflow</h2>
                  <p>Choose which workspace alerts and defaults apply to your projects.</p>
                </div>
              </div>

              {prefsError && <p className="business-error-message" role="alert">{prefsError}</p>}
              {prefsSaved && (
                <p className="biz-v2-success-banner" role="status">
                  <CheckCircle2 size={16} aria-hidden="true" />
                  <span>{prefsSaved}</span>
                </p>
              )}

              <div className="biz-v2-toggle-list">
                <label className="biz-v2-toggle-row">
                  <input
                    type="checkbox"
                    checked={prefs.notifyApprovalReady}
                    onChange={(event) => setPrefs((p) => ({ ...p, notifyApprovalReady: event.target.checked }))}
                  />
                  <span>
                    <strong>Blueprint approval alerts</strong>
                    <small>Highlight projects awaiting blueprint approval in the top notification bell.</small>
                  </span>
                </label>

                <label className="biz-v2-toggle-row">
                  <input
                    type="checkbox"
                    checked={prefs.notifyAgentFailures}
                    onChange={(event) => setPrefs((p) => ({ ...p, notifyAgentFailures: event.target.checked }))}
                  />
                  <span>
                    <strong>AI agent pipeline alerts</strong>
                    <small>Surface recent extraction, analysis, and planning activity in notifications.</small>
                  </span>
                </label>

                <label className="biz-v2-toggle-row">
                  <input
                    type="checkbox"
                    checked={prefs.autoOpenClientAgent}
                    onChange={(event) => setPrefs((p) => ({ ...p, autoOpenClientAgent: event.target.checked }))}
                  />
                  <span>
                    <strong>Client Agent focus mode</strong>
                    <small>Prioritize the Client Agent conversation panel when opening draft workspaces.</small>
                  </span>
                </label>
              </div>

              <div className="biz-v2-form-actions">
                <Button className="biz-v2-create-btn" type="submit" disabled={savingPrefs}>
                  <Sliders size={15} aria-hidden="true" />
                  <span>{savingPrefs ? 'Saving…' : 'Save Preferences'}</span>
                </Button>
              </div>
            </form>

            <form className="biz-v2-panel" onSubmit={(event) => void handlePasswordChange(event)}>
              <div className="biz-v2-panel-head">
                <span className="biz-v2-domain-icon"><KeyRound size={18} /></span>
                <div>
                  <h2>Security &amp; Session</h2>
                  <p>Update your account password or sign out of your current session.</p>
                </div>
              </div>

              {passwordError && <p className="business-error-message" role="alert">{passwordError}</p>}
              {passwordMessage && (
                <p className="biz-v2-success-banner" role="status">
                  <CheckCircle2 size={16} aria-hidden="true" />
                  <span>{passwordMessage}</span>
                </p>
              )}

              <label>
                New password
                <input
                  type="password"
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                  placeholder="Minimum 8 characters"
                  minLength={8}
                  required
                />
              </label>

              <label>
                Confirm new password
                <input
                  type="password"
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  placeholder="Re-enter new password"
                  minLength={8}
                  required
                />
              </label>

              <div className="biz-v2-form-actions">
                <Button className="biz-v2-create-btn" type="submit" disabled={savingPassword}>
                  {savingPassword ? 'Updating…' : 'Update Password'}
                </Button>
                <Button type="button" variant="outline" onClick={() => void signOut()}>
                  Sign out
                </Button>
              </div>
            </form>
          </div>
        </section>
      </main>
    </BusinessAppShell>
  )
}
