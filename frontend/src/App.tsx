import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import { ProtectedRoute } from './components/auth/ProtectedRoute';
import { AppShell } from './components/layout/AppShell';
import { AuthProvider } from './context/AuthContext';
import { useHealth } from './hooks/useHealth';
import { AccountSettingsPage } from './pages/AccountSettingsPage';
import { AIEvaluationPage } from './pages/AIEvaluationPage';
import { DashboardPage } from './pages/DashboardPage';
import { DistributedProcessingPage } from './pages/DistributedProcessingPage';
import { IngestionPage } from './pages/IngestionPage';
import { KnowledgeGraphPage } from './pages/KnowledgeGraphPage';
import { LoginPage } from './pages/LoginPage';
import { MultimodalIntelligencePage } from './pages/MultimodalIntelligencePage';
import { PlaceholderPage } from './pages/PlaceholderPage';
import { ProfilePage } from './pages/ProfilePage';
import { RagWorkspacePage } from './pages/RagWorkspacePage';
import { RealTimeIntelligencePage } from './pages/RealTimeIntelligencePage';
import { RegisterPage } from './pages/RegisterPage';
import { SearchPage } from './pages/SearchPage';
import { SettingsPage } from './pages/SettingsPage';
import type { NavSectionId } from './types/api';

const SECTION_META: Record<NavSectionId, { title: string; description: string }> = {
  overview: {
    title: 'Foundation Overview',
    description: 'Live backend connectivity and architecture boundaries.',
  },
  knowledge: {
    title: 'Search & Discovery',
    description:
      'Retrieve relevant document chunks using Keyword, Semantic Vector, and Hybrid RRF search with Knowledge Graph entity filters.',
  },
  graph: {
    title: 'Knowledge Graph Engine',
    description:
      'Explore extracted entities, evidence-backed relationships, graph topology, and Neo4j synchronization.',
  },
  pipelines: {
    title: 'Data Ingestion Engine',
    description:
      'Upload, validate, deduplicate, and track enterprise documents and ingestion jobs.',
  },
  distributed: {
    title: 'Distributed Processing Engine',
    description:
      'Monitor Celery + Redis task queues, workers, retries, cancellations, and execution history.',
  },
  agents: {
    title: 'Advanced RAG & Reasoning',
    description:
      'Ask evidence-grounded questions with citations, conflict detection, and multi-turn conversations.',
  },
  multimodal: {
    title: 'Multimodal Intelligence Engine',
    description:
      'Detect, validate, and extract metadata, tables, OCR, audio, and video timelines with full provenance.',
  },
  realtime: {
    title: 'Real-Time Intelligence Pipeline',
    description:
      'Monitor live domain events, transactional outbox delivery, notifications, dead letters, and subscriptions.',
  },
  evaluations: {
    title: 'AI Reliability & Evaluation',
    description:
      'Measure retrieval, RAG citations, Knowledge Graph, multimodal CER/WER, safety, and regression baselines.',
  },
  settings: {
    title: 'System Configuration',
    description: 'Live read-only platform configuration profile.',
  },
};

function WorkspaceRouteView({
  section,
  overrideTitle,
  children,
}: {
  section: NavSectionId;
  overrideTitle?: string;
  children?: React.ReactNode;
}) {
  const navigate = useNavigate();
  const health = useHealth();
  const meta = SECTION_META[section];

  const handleSelectSection = (id: NavSectionId) => {
    navigate(id === 'overview' ? '/' : `/${id}`);
  };

  return (
    <AppShell
      title={overrideTitle ?? meta.title}
      activeSection={section}
      onSelectSection={handleSelectSection}
      apiOnline={Boolean(health.data && health.data.status === 'ok')}
      loading={health.loading}
      onRefresh={health.refresh}
    >
      {children ? (
        children
      ) : section === 'overview' ? (
        <DashboardPage health={health} />
      ) : section === 'knowledge' ? (
        <SearchPage />
      ) : section === 'pipelines' ? (
        <IngestionPage />
      ) : section === 'distributed' ? (
        <DistributedProcessingPage />
      ) : section === 'graph' ? (
        <KnowledgeGraphPage />
      ) : section === 'agents' ? (
        <RagWorkspacePage />
      ) : section === 'multimodal' ? (
        <MultimodalIntelligencePage />
      ) : section === 'realtime' ? (
        <RealTimeIntelligencePage />
      ) : section === 'evaluations' ? (
        <AIEvaluationPage />
      ) : section === 'settings' ? (
        <SettingsPage />
      ) : (
        <PlaceholderPage title={meta.title} description={meta.description} />
      )}
    </AppShell>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      <Route
        path="/"
        element={
          <ProtectedRoute>
            <WorkspaceRouteView section="overview" />
          </ProtectedRoute>
        }
      />
      <Route
        path="/dashboard"
        element={
          <ProtectedRoute>
            <WorkspaceRouteView section="overview" />
          </ProtectedRoute>
        }
      />
      {(
        [
          'knowledge',
          'graph',
          'pipelines',
          'distributed',
          'agents',
          'multimodal',
          'realtime',
          'evaluations',
          'settings',
        ] as NavSectionId[]
      ).map((section) => (
        <Route
          key={section}
          path={`/${section}`}
          element={
            <ProtectedRoute>
              <WorkspaceRouteView section={section} />
            </ProtectedRoute>
          }
        />
      ))}

      <Route
        path="/profile"
        element={
          <ProtectedRoute>
            <WorkspaceRouteView section="settings" overrideTitle="User Profile">
              <ProfilePage />
            </WorkspaceRouteView>
          </ProtectedRoute>
        }
      />
      <Route
        path="/account-settings"
        element={
          <ProtectedRoute>
            <WorkspaceRouteView section="settings" overrideTitle="Account Settings">
              <AccountSettingsPage />
            </WorkspaceRouteView>
          </ProtectedRoute>
        }
      />

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
