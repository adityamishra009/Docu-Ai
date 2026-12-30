import type { HealthResponse } from "../types/rag";

interface TopBarProps {
  health: HealthResponse | null;
  healthError: string | null;
  isCheckingHealth: boolean;
  onRefresh: () => void;
}

export function TopBar({
  health,
  healthError,
  isCheckingHealth,
  onRefresh,
}: TopBarProps) {
  const isOnline = Boolean(health && health.status === "ok" && !healthError);

  return (
    <header className="topbar">
      <div className="topbar-brand">
        <div className="brand-mark" aria-hidden="true">
          D
        </div>
        <div>
          <h1 className="brand-title">Docu-AI</h1>
          <p className="brand-subtitle">Grounded RAG Workspace</p>
        </div>
      </div>

      <div className="topbar-status">
        {health && !healthError && (
          <div className="meta-pills">
            <span className="meta-pill" title="Indexed documents">
              {health.documents_indexed}{" "}
              {health.documents_indexed === 1 ? "doc" : "docs"}
            </span>
            <span className="meta-pill mono" title="Embedding model">
              {health.embedding_model.split("/").pop()}
            </span>
            <span className="meta-pill mono" title="LLM model">
              {health.llm_model}
            </span>
          </div>
        )}

        <div
          className={`health-badge ${isOnline ? "online" : "offline"}`}
          title={healthError ?? "Backend connected"}
        >
          <span className="health-dot" />
          <span>
            {isCheckingHealth
              ? "Checking..."
              : isOnline
              ? "API Online"
              : "API Offline"}
          </span>
        </div>

        <button
          type="button"
          className="btn-ghost"
          onClick={onRefresh}
          disabled={isCheckingHealth}
          title="Refresh status and documents"
        >
          Refresh
        </button>
      </div>
    </header>
  );
}
