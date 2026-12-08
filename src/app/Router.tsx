import { lazy, Suspense } from 'react';
import { Navigate, Outlet, Route, Routes } from 'react-router-dom';
import { useAuthStore } from '@/store/authStore';
import { DashboardLayout } from '@/layouts/DashboardLayout';
import { AuthLayout } from '@/layouts/AuthLayout';
import { PageSkeleton } from '@/components/shared';

const DashboardPage = lazy(() => import('@/pages/DashboardPage'));
const DeveloperHubPage = lazy(() => import('@/pages/DeveloperHubPage'));
const ServersPage = lazy(() => import('@/pages/ServersPage'));
const ServerDetailsPage = lazy(() => import('@/pages/ServerDetailsPage'));
const RegistryPage = lazy(() => import('@/pages/RegistryPage'));
const ToolExplorerPage = lazy(() => import('@/pages/ToolExplorerPage'));
const ResourcesPage = lazy(() => import('@/pages/ResourcesPage'));
const PromptsPage = lazy(() => import('@/pages/PromptsPage'));
const PlaygroundPage = lazy(() => import('@/pages/PlaygroundPage'));
const ProtocolInspectorPage = lazy(() => import('@/pages/ProtocolInspectorPage'));
const WorkflowBuilderPage = lazy(() => import('@/pages/WorkflowBuilderPage'));
const AIAssistantPage = lazy(() => import('@/pages/AIAssistantPage'));
const ExecutionHistoryPage = lazy(() => import('@/pages/ExecutionHistoryPage'));
const ApprovalsPage = lazy(() => import('@/pages/ApprovalsPage'));
const SecurityCenterPage = lazy(() => import('@/pages/SecurityCenterPage'));
const AnalyticsPage = lazy(() => import('@/pages/AnalyticsPage'));
const AuditLogsPage = lazy(() => import('@/pages/AuditLogsPage'));
const SettingsPage = lazy(() => import('@/pages/SettingsPage'));
const LoginPage = lazy(() => import('@/pages/LoginPage'));
const GoogleCallbackPage = lazy(() => import('@/pages/GoogleCallbackPage'));
const AtlassianCallbackPage = lazy(() => import('@/pages/AtlassianCallbackPage'));
const RegisterPage = lazy(() => import('@/pages/RegisterPage'));
const UnauthorizedPage = lazy(() => import('@/pages/UnauthorizedPage'));
const NotFoundPage = lazy(() => import('@/pages/NotFoundPage'));

function RequireAuth() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  return <Outlet />;
}

function DefaultHomeRedirect() {
  const role = useAuthStore((s) => s.session?.user?.role);
  return <Navigate to={role === 'developer' ? '/my-apps' : '/dashboard'} replace />;
}

export function AppRouter() {
  return (
    <Suspense fallback={<div className="p-6"><PageSkeleton /></div>}>
      <Routes>
        <Route element={<AuthLayout />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/auth/callback" element={<LoginPage />} />
          <Route path="/auth/google/callback" element={<GoogleCallbackPage />} />
          <Route path="/auth/atlassian/callback" element={<AtlassianCallbackPage />} />
          <Route path="/register" element={<RegisterPage />} />
        </Route>

        <Route element={<RequireAuth />}>
          <Route element={<DashboardLayout />}>
            <Route path="/" element={<DefaultHomeRedirect />} />
            <Route path="/my-apps" element={<DeveloperHubPage />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/servers" element={<ServersPage />} />
            <Route path="/servers/:serverId" element={<ServerDetailsPage />} />
            <Route path="/registry" element={<RegistryPage />} />
            <Route path="/tools" element={<ToolExplorerPage />} />
            <Route path="/resources" element={<ResourcesPage />} />
            <Route path="/prompts" element={<PromptsPage />} />
            <Route path="/playground" element={<PlaygroundPage />} />
            <Route path="/inspector" element={<ProtocolInspectorPage />} />
            <Route path="/workflows" element={<WorkflowBuilderPage />} />
            <Route path="/assistant" element={<AIAssistantPage />} />
            <Route path="/executions" element={<ExecutionHistoryPage />} />
            <Route path="/approvals" element={<ApprovalsPage />} />
            <Route path="/security" element={<SecurityCenterPage />} />
            <Route path="/analytics" element={<AnalyticsPage />} />
            <Route path="/audit-logs" element={<AuditLogsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/unauthorized" element={<UnauthorizedPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
