import { Route, Routes } from 'react-router-dom';
import { AppShell } from './components/AppShell';
import { EntryIntro } from './components/EntryIntro';
import { ErrorBoundary } from './components/ErrorBoundary';
import { ToastProvider } from './components/Toast';
import { AnalysisResultPage } from './pages/AnalysisResultPage';
import { ComparePage } from './pages/ComparePage';
import { HistoryPage } from './pages/HistoryPage';
import { NotFoundPage } from './pages/NotFoundPage';
import { OverviewPage } from './pages/OverviewPage';
import { RepositoriesPage } from './pages/RepositoriesPage';

export function App() {
  return (
    <ToastProvider>
      <ErrorBoundary>
        <EntryIntro />
        <AppShell>
          <Routes>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/repositories" element={<RepositoriesPage />} />
            <Route path="/compare" element={<ComparePage />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/analysis/:analysisId" element={<AnalysisResultPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </AppShell>
      </ErrorBoundary>
    </ToastProvider>
  );
}
