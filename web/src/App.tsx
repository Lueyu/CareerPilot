import React, { lazy, Suspense } from 'react';
import { AppStateProvider } from './components/AppState';
import ImportMonitor from './components/ImportMonitor';
import WorkspaceLogin, { useWorkspaceSession } from './components/WorkspaceLogin';
import { WorkspacePodcastPlayer } from './podcasts/PodcastPlayer';

const InterviewWorkspace = lazy(() => import('./interview/InterviewWorkspace'));

function SessionScopedWorkspace() {
  const { sessionNamespaceKey, activeWorkspace } = useWorkspaceSession();
  return (
    <React.Fragment key={sessionNamespaceKey}>
      <AppStateProvider>
        <WorkspacePodcastPlayer key={`${sessionNamespaceKey}:${activeWorkspace}`}>
          <Suspense fallback={<p role="status">正在打开工作区…</p>}>
            <InterviewWorkspace />
          </Suspense>
          <ImportMonitor reviewPath="/library/notes?review=1" />
        </WorkspacePodcastPlayer>
      </AppStateProvider>
    </React.Fragment>
  );
}

export default function App() {
  return (
    <WorkspaceLogin hideTopSignOut>
      <SessionScopedWorkspace />
    </WorkspaceLogin>
  );
}
