import { Navigate, Route, Routes } from 'react-router-dom'

import { LoginPage } from '../pages/LoginPage'
import { SignupPage } from '../pages/SignupPage'
import { AuthenticatedPage } from '../pages/AuthenticatedPage'
import { UnauthorizedPage } from '../pages/UnauthorizedPage'
import { BusinessDashboardPage } from '../pages/BusinessDashboardPage'
import { BusinessProjectsPage } from '../pages/BusinessProjectsPage'
import { BusinessClientAgentPage } from '../pages/BusinessClientAgentPage'
import { BusinessAgentActivityPage } from '../pages/BusinessAgentActivityPage'
import { BusinessWorkspaceHubPage } from '../pages/BusinessWorkspaceHubPage'
import { BusinessReportsPage } from '../pages/BusinessReportsPage'
import { BusinessProfilePage } from '../pages/BusinessProfilePage'
import { BusinessSettingsPage } from '../pages/BusinessSettingsPage'
import { NewProjectPage } from '../pages/NewProjectPage'
import { ProjectDetailPage } from '../pages/ProjectDetailPage'
import { LearnerProjectsPage } from '../pages/LearnerProjectsPage'
import { LearnerProjectOverviewPage } from '../pages/LearnerProjectOverviewPage'
import { LearnerStartedTaskWorkspacePage } from '../pages/LearnerTaskWorkspacePage'
import { LearnerProgressPage } from '../pages/LearnerProgressPage'
import { LearnerSkillsPage } from '../pages/LearnerSkillsPage'
import { LearnerAgentsPage } from '../pages/LearnerAgentsPage'
import { ProtectedRoute } from './ProtectedRoute'
import { LearnerAppShell } from '../components/LearnerAppShell'

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<SignupPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/unauthorized" element={<UnauthorizedPage />} />
      <Route element={<ProtectedRoute />}>
        <Route path="/app" element={<AuthenticatedPage />} />
      </Route>
      <Route element={<ProtectedRoute roles={['admin']} />}>
        <Route path="/admin" element={<AuthenticatedPage />} />
      </Route>
      <Route element={<ProtectedRoute roles={['business', 'admin']} />}>
        <Route path="/business/dashboard" element={<BusinessDashboardPage />} />
        <Route path="/business/projects" element={<BusinessProjectsPage />} />
        <Route path="/business/client-agent" element={<BusinessClientAgentPage />} />
        <Route path="/business/agent-activity" element={<BusinessAgentActivityPage />} />
        <Route path="/business/workspace" element={<BusinessWorkspaceHubPage />} />
        <Route path="/business/reports" element={<BusinessReportsPage />} />
        <Route path="/business/profile" element={<BusinessProfilePage />} />
        <Route path="/business/settings" element={<BusinessSettingsPage />} />
        <Route element={<ProtectedRoute roles={['business']} />}>
          <Route path="/business/projects/new" element={<NewProjectPage />} />
          <Route path="/business/projects/:projectId/intake" element={<NewProjectPage />} />
        </Route>
        <Route path="/business/projects/:projectId" element={<ProjectDetailPage />} />
      </Route>
      <Route element={<ProtectedRoute roles={['learner']} />}>
        <Route element={<LearnerAppShell />}>
          <Route path="/learner/projects" element={<LearnerProjectsPage />} />
          <Route path="/learner/progress" element={<LearnerProgressPage />} />
          <Route path="/learner/skills" element={<LearnerSkillsPage />} />
          <Route path="/learner/agents" element={<LearnerAgentsPage />} />
          <Route path="/learner/projects/:projectId" element={<LearnerProjectOverviewPage />} />
          <Route
            path="/learner/projects/:projectId/tasks/:taskId/workspace"
            element={<LearnerStartedTaskWorkspacePage />}
          />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
