import { useCallback, useEffect, useState } from "react";

import { ChatPanel } from "./components/ChatPanel";
import { DocumentPanel } from "./components/DocumentPanel";
import { TopBar } from "./components/TopBar";
import { getHealth, listDocuments } from "./services/api";
import type { DocumentInfo, HealthResponse } from "./types/rag";

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [isCheckingHealth, setIsCheckingHealth] = useState(true);

  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [docsError, setDocsError] = useState<string | null>(null);
  const [isLoadingDocs, setIsLoadingDocs] = useState(true);

  const refreshAll = useCallback(async () => {
    setIsCheckingHealth(true);
    setIsLoadingDocs(true);

    const [healthResult, docsResult] = await Promise.allSettled([
      getHealth(),
      listDocuments(),
    ]);

    if (healthResult.status === "fulfilled") {
      setHealth(healthResult.value);
      setHealthError(null);
    } else {
      setHealth(null);
      setHealthError(
        healthResult.reason instanceof Error
          ? healthResult.reason.message
          : "Health check failed."
      );
    }

    if (docsResult.status === "fulfilled") {
      setDocuments(docsResult.value);
      setDocsError(null);
    } else {
      setDocsError(
        docsResult.reason instanceof Error
          ? docsResult.reason.message
          : "Failed to load documents."
      );
    }

    setIsCheckingHealth(false);
    setIsLoadingDocs(false);
  }, []);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  const isBackendOnline = Boolean(health && health.status === "ok" && !healthError);

  return (
    <div className="app-shell">
      <TopBar
        health={health}
        healthError={healthError}
        isCheckingHealth={isCheckingHealth}
        onRefresh={() => void refreshAll()}
      />

      <main className="workspace">
        <DocumentPanel
          documents={documents}
          isLoading={isLoadingDocs}
          loadError={docsError}
          onDocumentsChanged={refreshAll}
        />
        <ChatPanel documents={documents} isBackendOnline={isBackendOnline} />
      </main>
    </div>
  );
}

export default App;
