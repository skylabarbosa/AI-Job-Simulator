import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'

import { Button, ButtonLink } from '../components/ui/button'
import { BusinessAppShell } from '../components/BusinessAppShell'
import { ApiError } from '../services/api/client'
import {
  createClientSubmission,
  getClientSubmissionAttachmentUrl,
  getClientSubmissionByProject,
  restoreClientSubmissionDraft,
  saveClientSubmissionDraft,
  submitClientSubmissionVersion,
  uploadClientSubmissionAttachment,
  projectInputFromClientSubmission,
  type ClientSubmissionAttachment,
  type ClientSubmission,
  type ClientSubmissionDraftInput,
} from '../services/api/clientSubmissions'
import { getProject, createProject, updateProject } from '../services/api/projects'

const emptyDraft: ClientSubmissionDraftInput = {
  project_title: '',
  business_problem: '',
  industry: '',
  current_situation: '',
  expected_outcome: '',
  requirements: '',
  constraints: '',
}

function draftFromSubmission(submission: ClientSubmission): ClientSubmissionDraftInput {
  const saved = submission.submission.draft_structured_payload
  return {
    project_title: saved?.project_title ?? '',
    business_problem: saved?.business_problem ?? submission.submission.draft_raw_submission ?? '',
    industry: saved?.industry ?? '',
    current_situation: saved?.current_situation ?? '',
    expected_outcome: saved?.expected_outcome ?? '',
    requirements: saved?.requirements ?? '',
    constraints: saved?.constraints ?? '',
  }
}

export function NewProjectPage() {
  const { projectId: routeProjectId } = useParams<{ projectId: string }>()
  const [form, setForm] = useState(emptyDraft)
  const [projectId, setProjectId] = useState<string | null>(routeProjectId ?? null)
  const [submission, setSubmission] = useState<ClientSubmission | null>(null)
  const [attachments, setAttachments] = useState<ClientSubmissionAttachment[]>([])
  const [pendingFiles, setPendingFiles] = useState<File[]>([])
  const [loadedProjectId, setLoadedProjectId] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [autoSaving, setAutoSaving] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const savingRef = useRef(false)
  const formRevision = useRef(0)
  const formElement = useRef<HTMLFormElement>(null)
  const loading = Boolean(routeProjectId && loadedProjectId !== routeProjectId)

  useEffect(() => {
    if (!routeProjectId) {
      return
    }

    let active = true
    void getClientSubmissionByProject(routeProjectId)
      .then((loadedSubmission) => {
        if (!active) return
        setSubmission(loadedSubmission)
        setForm(draftFromSubmission(loadedSubmission))
        setAttachments(loadedSubmission.submission.draft_structured_payload?.attachments ?? [])
      })
      .catch(async (requestError) => {
        if (!active) return
        if (requestError instanceof ApiError && requestError.status === 404) {
          try {
            const project = await getProject(routeProjectId)
            if (!active) return
            setForm({
              ...emptyDraft,
              project_title: project.name,
              business_problem: project.business_problem ?? '',
              requirements: project.work_requirements ?? '',
              expected_outcome: project.desired_outcome ?? '',
            })
          } catch (projectError) {
            console.error('Unable to load the project intake.', projectError)
            setError('We could not load this project intake right now.')
          }
          return
        }
        console.error('Unable to load the client submission draft.', requestError)
        setError('We could not load this project intake right now.')
      })
      .finally(() => {
        if (active) setLoadedProjectId(routeProjectId)
      })

    return () => {
      active = false
    }
  }, [routeProjectId])

  useEffect(() => {
    if (!submission || !dirty || loading || saving || submitting || autoSaving) return
    const submissionId = submission.submission.id
    const revision = formRevision.current
    const timer = window.setTimeout(() => {
      setAutoSaving(true)
      setError(null)
      void updateProject(
        submission.submission.project_id,
        projectInputFromClientSubmission(form),
      )
        .then(() => saveClientSubmissionDraft(submissionId, form))
        .then((updated) => {
          setSubmission(updated)
          setAttachments(updated.submission.draft_structured_payload?.attachments ?? [])
          if (formRevision.current === revision) {
            setDirty(false)
            setNotice('Draft saved')
          }
        })
        .catch((requestError) => {
          console.error('Unable to autosave the client submission draft.', requestError)
          setError('Your latest changes are not saved yet. Use Save draft to retry.')
        })
        .finally(() => setAutoSaving(false))
    }, 800)
    return () => window.clearTimeout(timer)
  }, [form, submission, dirty, loading, saving, submitting, autoSaving])

  const updateField = (field: keyof ClientSubmissionDraftInput, value: string) => {
    formRevision.current += 1
    setForm((current) => ({ ...current, [field]: value }))
    setDirty(true)
    setNotice(null)
  }

  const persistDraft = async (): Promise<ClientSubmission | null> => {
    if (savingRef.current) return null
    if (!formElement.current?.checkValidity()) {
      formElement.current?.reportValidity()
      setError('Complete the required fields before saving your intake.')
      return null
    }

    savingRef.current = true
    setSaving(true)
    setError(null)
    setNotice(null)
    try {
      let saved: ClientSubmission
      let id = projectId
      if (!id) {
        const project = await createProject(projectInputFromClientSubmission(form))
        id = project.id
        setProjectId(id)
      } else {
        await updateProject(id, projectInputFromClientSubmission(form))
      }

      if (!submission) {
        saved = await createClientSubmission(id, form)
      } else {
        saved = await saveClientSubmissionDraft(submission.submission.id, form)
      }
      setSubmission(saved)
      setAttachments(saved.submission.draft_structured_payload?.attachments ?? [])
      setDirty(false)

      const uploaded = [...pendingFiles]
      for (const file of uploaded) {
        const result = await uploadClientSubmissionAttachment(saved.submission.id, file)
        setAttachments((current) => [...current, result.attachment])
        setPendingFiles((current) => current.filter((pending) => pending !== file))
      }
      if (uploaded.length > 0) {
        saved = await getClientSubmissionByProject(id)
        setSubmission(saved)
        setAttachments(saved.submission.draft_structured_payload?.attachments ?? [])
      }

      setNotice('Draft saved to your business workspace')
      return saved
    } catch (requestError) {
      console.error('Unable to save the client submission draft.', requestError)
      setError(projectId
        ? 'We could not save your intake or supporting files. Please retry; your project remains available.'
        : 'We could not create your intake right now. Please try again.')
      return null
    } finally {
      savingRef.current = false
      setSaving(false)
    }
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setSubmitting(true)
    try {
      const saved = await persistDraft()
      if (!saved) return
      const result = await submitClientSubmissionVersion(saved.submission.id)
      const refreshed = await getClientSubmissionByProject(saved.submission.project_id)
      setSubmission(refreshed)
      setAttachments(refreshed.submission.draft_structured_payload?.attachments ?? [])
      setNotice(`Requirements submitted as version ${result.version.version}`)
      setDirty(false)
    } catch (requestError) {
      console.error('Unable to submit the client requirements.', requestError)
      setError('Your draft is saved, but we could not submit it. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleRestoreLatest = async () => {
    if (!submission) return
    setError(null)
    try {
      const restored = await restoreClientSubmissionDraft(submission.submission.id)
      setSubmission(restored)
      setForm(draftFromSubmission(restored))
      setAttachments(restored.submission.draft_structured_payload?.attachments ?? [])
      setDirty(false)
      setNotice('Latest submitted version restored as your working draft')
    } catch (requestError) {
      console.error('Unable to restore the submitted requirements.', requestError)
      setError('We could not restore the latest submitted version.')
    }
  }

  const handleAttachmentDownload = async (attachmentId: string) => {
    if (!submission) return
    try {
      const { url } = await getClientSubmissionAttachmentUrl(submission.submission.id, attachmentId)
      window.open(url, '_blank', 'noopener,noreferrer')
    } catch (requestError) {
      console.error('Unable to download client submission attachment.', requestError)
      setError('We could not open this supporting file.')
    }
  }

  const canEdit = !loading && !saving && !submitting && !autoSaving
  const inputLabel = routeProjectId ? 'Edit business intake' : 'Business client intake'

  return (
    <BusinessAppShell>
      <main className="business-shell">
        <section className="business-content business-form-panel intake-panel" aria-labelledby="intake-title">
          <Link className="business-back-link" to="/business/projects">Back to projects</Link>
          <div className="auth-eyebrow">Business workspace</div>
          <h1 id="intake-title">{inputLabel}</h1>
          <p className="auth-lede">
            Tell us about the real workplace challenge, the outcome you need, and the requirements that shape a useful solution.
            You can save a draft, return to it later, and submit updated versions as your needs evolve.
          </p>

          {loading ? (
            <p className="business-muted" role="status">Loading your saved intake…</p>
          ) : (
            <>
              {error && <p className="business-error-message" role="alert">{error}</p>}
              <form className="project-form intake-form" ref={formElement} onSubmit={handleSubmit}>
                <fieldset className="project-form-group intake-form-group">
                  <legend>Business problem</legend>
                  <label>
                    Project title
                    <input
                      value={form.project_title}
                      maxLength={200}
                      onChange={(event) => updateField('project_title', event.target.value)}
                      required
                      disabled={!canEdit}
                    />
                  </label>
                  <label>
                    Business problem
                    <textarea
                      value={form.business_problem}
                      maxLength={20000}
                      onChange={(event) => updateField('business_problem', event.target.value)}
                      placeholder="What challenge or opportunity should this project address?"
                      required
                      disabled={!canEdit}
                    />
                  </label>
                  <label>
                    Business domain or industry
                    <input
                      value={form.industry}
                      maxLength={200}
                      onChange={(event) => updateField('industry', event.target.value)}
                      placeholder="For example, retail, healthcare, or financial services"
                      required
                      disabled={!canEdit}
                    />
                  </label>
                  <label>
                    Current situation
                    <textarea
                      value={form.current_situation}
                      maxLength={20000}
                      onChange={(event) => updateField('current_situation', event.target.value)}
                      placeholder="Describe the current process, evidence, and who is affected."
                      required
                      disabled={!canEdit}
                    />
                  </label>
                </fieldset>

                <fieldset className="project-form-group intake-form-group">
                  <legend>Outcome and working requirements</legend>
                  <label>
                    Expected outcome
                    <textarea
                      value={form.expected_outcome}
                      maxLength={20000}
                      onChange={(event) => updateField('expected_outcome', event.target.value)}
                      placeholder="What should be different, and how will you recognize a useful result?"
                      required
                      disabled={!canEdit}
                    />
                  </label>
                  <label>
                    Requirements
                    <textarea
                      value={form.requirements}
                      maxLength={20000}
                      onChange={(event) => updateField('requirements', event.target.value)}
                      placeholder="List the work, deliverables, decisions, or capabilities the solution must include."
                      required
                      disabled={!canEdit}
                    />
                  </label>
                  <label>
                    Constraints
                    <textarea
                      value={form.constraints}
                      maxLength={20000}
                      onChange={(event) => updateField('constraints', event.target.value)}
                      placeholder="Optional: note timelines, tools, policies, or other limits."
                      disabled={!canEdit}
                    />
                  </label>
                </fieldset>

                <fieldset className="project-form-group intake-form-group">
                  <legend>Supporting data and documents</legend>
                  <label>
                    Add files (optional)
                    <input
                      type="file"
                      multiple
                      accept=".csv,.xls,.xlsx,.pdf,.doc,.docx,.txt"
                      onChange={(event) => {
                        const selected = Array.from(event.target.files ?? [])
                        setPendingFiles((current) => [...current, ...selected])
                        setError(null)
                        event.target.value = ''
                      }}
                      disabled={!canEdit}
                    />
                  </label>
                  <p className="business-field-help">
                    CSV, Excel, PDF, Word, or text files; each file can be up to 10 MB. Files are stored privately and are only available to your project owner account.
                  </p>
                  {pendingFiles.length > 0 && (
                    <ul className="intake-attachments" aria-label="Files waiting to upload">
                      {pendingFiles.map((file, index) => (
                        <li key={`${file.name}-${file.lastModified}-${index}`}>
                          <span>{file.name} — upload when the draft is saved</span>
                          <Button
                            type="button"
                            variant="ghost"
                            size="xs"
                            onClick={() => setPendingFiles((current) => current.filter((_, itemIndex) => itemIndex !== index))}
                          >
                            Remove
                          </Button>
                        </li>
                      ))}
                    </ul>
                  )}
                  {attachments && attachments.length > 0 && (
                    <ul className="intake-attachments" aria-label="Saved supporting files">
                      {attachments.map((attachment) => (
                        <li key={attachment.id}>
                          <button
                            type="button"
                            className="intake-attachment-link"
                            onClick={() => void handleAttachmentDownload(attachment.id)}
                          >
                            {attachment.file_name}
                          </button>
                          <span>{(attachment.file_size / (1024 * 1024)).toFixed(2)} MB</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </fieldset>

                <div className="project-form-actions intake-actions" aria-live="polite">
                  <span className="draft-saved-indicator" role="status">
                    {saving || autoSaving ? 'Saving draft…' : notice ?? (dirty ? 'Unsaved changes' : '')}
                  </span>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => void persistDraft()}
                    disabled={saving || submitting || autoSaving}
                  >
                    {saving ? 'Saving…' : 'Save draft'}
                  </Button>
                  <Button type="submit" disabled={saving || submitting || autoSaving}>
                    {submitting
                      ? 'Submitting…'
                      : submission?.versions.length
                        ? 'Submit new version'
                        : 'Submit requirements'}
                  </Button>
                  {projectId && (
                    <ButtonLink variant="ghost" to={`/business/projects/${projectId}`}>
                      Project overview
                    </ButtonLink>
                  )}
                </div>
              </form>

              {submission && submission.versions.length > 0 && (
                <section className="intake-version-history" aria-labelledby="intake-versions-title">
                  <div className="intake-history-heading">
                    <div>
                      <h2 id="intake-versions-title">Submitted versions</h2>
                      <p>Each submitted snapshot is immutable. Editing this form saves a separate working draft.</p>
                    </div>
                    <Button type="button" variant="outline" onClick={() => void handleRestoreLatest()} disabled={saving || submitting}>
                      Restore latest version
                    </Button>
                  </div>
                  <ol>
                    {submission.versions.map((version) => (
                      <li key={version.id}>
                        <strong>Version {version.version}</strong>
                        <time dateTime={version.submitted_at}>
                          {new Date(version.submitted_at).toLocaleString()}
                        </time>
                        <code title={version.content_hash}>SHA-256 {version.content_hash.slice(0, 16)}…</code>
                      </li>
                    ))}
                  </ol>
                </section>
              )}
            </>
          )}
        </section>
      </main>
    </BusinessAppShell>
  )
}
