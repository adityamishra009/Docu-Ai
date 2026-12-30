import { Fragment, useState } from "react";
import type { FormEvent } from "react";

import { queryDocuments } from "../services/api";
import type { ChatMessage, DocumentInfo, SourceChunk } from "../types/rag";

interface ChatPanelProps {
  documents: DocumentInfo[];
  isBackendOnline: boolean;
}

const TOP_K_OPTIONS = [2, 4, 6, 8];

export function ChatPanel({ documents, isBackendOnline }: ChatPanelProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [topK, setTopK] = useState(4);
  const [isQuerying, setIsQuerying] = useState(false);

  // Tracks which chunk index (1-based citation) is open per assistant message.
  const [selectedChunkByMsg, setSelectedChunkByMsg] = useState<
    Record<string, number | null>
  >({});

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || isQuerying) return;

    const userMsg: ChatMessage = {
      id: `user-${Date.now()}`,
      role: "user",
      content: trimmed,
    };

    setMessages((prev) => [...prev, userMsg]);
    setQuestion("");
    setIsQuerying(true);

    try {
      const res = await queryDocuments({
        question: trimmed,
        top_k: topK,
        source_filter: sourceFilter || null,
      });

      const assistantId = `assistant-${Date.now()}`;
      const assistantMsg: ChatMessage = {
        id: assistantId,
        role: "assistant",
        content: res.answer,
        sources: res.sources,
        refused: res.refused,
        latency_ms: res.latency_ms,
        retrieval_ms: res.retrieval_ms,
        generation_ms: res.generation_ms,
        model_used: res.model_used,
        fallback_used: res.fallback_used,
      };

      setMessages((prev) => [...prev, assistantMsg]);
      if (res.sources.length > 0) {
        setSelectedChunkByMsg((prev) => ({ ...prev, [assistantId]: 0 }));
      }
    } catch (err) {
      const errorMsg: ChatMessage = {
        id: `error-${Date.now()}`,
        role: "assistant",
        content: "",
        error: err instanceof Error ? err.message : "Query failed.",
      };
      setMessages((prev) => [...prev, errorMsg]);
    } finally {
      setIsQuerying(false);
    }
  }

  function toggleChunkInspector(msgId: string, idx: number) {
    setSelectedChunkByMsg((prev) => ({
      ...prev,
      [msgId]: prev[msgId] === idx ? null : idx,
    }));
  }

  function renderCitedText(text: string, msgId: string, sources: SourceChunk[]) {
    const parts = text.split(/(\[\d+\])/g);

    return parts.map((part, i) => {
      const match = /^\[(\d+)\]$/.exec(part);
      if (!match) {
        return <Fragment key={i}>{part}</Fragment>;
      }

      const citationNum = Number(match[1]);
      const sourceIdx = citationNum - 1;
      const hasSource = sourceIdx >= 0 && sourceIdx < sources.length;

      if (!hasSource) {
        return <Fragment key={i}>{part}</Fragment>;
      }

      const isActive = selectedChunkByMsg[msgId] === sourceIdx;
      return (
        <button
          key={i}
          type="button"
          className={`citation-badge ${isActive ? "active" : ""}`}
          onClick={() => toggleChunkInspector(msgId, sourceIdx)}
          title={`Inspect source [${citationNum}]`}
        >
          [{citationNum}]
        </button>
      );
    });
  }

  return (
    <section className="panel chat-panel" aria-label="Grounded Q&A Chat">
      <div className="panel-header chat-header">
        <div>
          <h2 className="panel-title">Grounded Q&amp;A</h2>
          <p className="panel-subtitle">
            Answers strictly from retrieved document chunks
          </p>
        </div>

        <div className="query-controls">
          <label className="control-group">
            <span className="control-label">Source</span>
            <select
              className="select-input"
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
            >
              <option value="">All documents</option>
              {documents.map((doc) => (
                <option key={doc.source} value={doc.source}>
                  {doc.source}
                </option>
              ))}
            </select>
          </label>

          <label className="control-group">
            <span className="control-label">Top K</span>
            <select
              className="select-input"
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
            >
              {TOP_K_OPTIONS.map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <div className="chat-thread">
        {messages.length === 0 ? (
          <div className="chat-empty">
            <p className="chat-empty-title">Ask a question about your documents</p>
            <p className="chat-empty-hint">
              Responses include inline [1], [2] citations and a chunk inspector so you
              can verify every claim against the source text.
            </p>
          </div>
        ) : (
          messages.map((msg) => {
            if (msg.role === "user") {
              return (
                <div key={msg.id} className="msg msg-user">
                  <div className="msg-bubble-user">{msg.content}</div>
                </div>
              );
            }

            if (msg.error) {
              return (
                <div key={msg.id} className="msg msg-assistant">
                  <div className="banner error">{msg.error}</div>
                </div>
              );
            }

            const sources = msg.sources ?? [];
            const activeIdx = selectedChunkByMsg[msg.id] ?? null;
            const activeChunk =
              activeIdx !== null && activeIdx >= 0 && activeIdx < sources.length
                ? sources[activeIdx]
                : null;

            return (
              <div key={msg.id} className="msg msg-assistant">
                <div className="msg-card">
                  {msg.refused && (
                    <div className="refusal-banner">
                      {sources.length === 0
                        ? "Insufficient context (0 source chunks) — no indexed passages met the relevance threshold. Try rephrasing or clearing the source filter."
                        : "Insufficient context — the retrieved chunks did not contain enough information to answer this question."}
                    </div>
                  )}

                  {msg.fallback_used && msg.model_used && (
                    <div className="fallback-banner">
                      Primary model was unavailable; answered using fallback model{" "}
                      <span className="mono">{msg.model_used}</span>.
                    </div>
                  )}

                  <div className="msg-answer">
                    {renderCitedText(msg.content, msg.id, sources)}
                  </div>

                  <div className="msg-meta">
                    <span className="latency-pill">
                      {msg.latency_ms?.toFixed(0)} ms
                      {typeof msg.retrieval_ms === "number" &&
                        typeof msg.generation_ms === "number" && (
                          <>
                            {" "}
                            (retrieval {msg.retrieval_ms.toFixed(0)} ms · LLM{" "}
                            {msg.generation_ms.toFixed(0)} ms)
                          </>
                        )}
                    </span>
                    <span className="sources-summary">
                      {sources.length}{" "}
                      {sources.length === 1 ? "source chunk" : "source chunks"}
                    </span>
                    {msg.model_used && (
                      <span className="model-tag mono">{msg.model_used}</span>
                    )}
                  </div>

                  {sources.length > 0 && (
                    <div className="inspector">
                      <div className="inspector-tabs" role="tablist">
                        {sources.map((chunk, idx) => {
                          const isSelected = activeIdx === idx;
                          return (
                            <button
                              key={chunk.id ?? `${msg.id}-${idx}`}
                              type="button"
                              role="tab"
                              aria-selected={isSelected}
                              className={`inspector-tab ${isSelected ? "active" : ""}`}
                              onClick={() => toggleChunkInspector(msg.id, idx)}
                            >
                              <span className="tab-num">[{idx + 1}]</span>
                              <span className="tab-source">
                                {chunk.source ?? "unknown"}
                              </span>
                              {typeof chunk.score === "number" && (
                                <span className="tab-score">
                                  {(chunk.score * 100).toFixed(0)}%
                                </span>
                              )}
                            </button>
                          );
                        })}
                      </div>

                      {activeChunk && (
                        <div className="inspector-body">
                          <div className="inspector-meta">
                            <span>
                              <strong>Source:</strong> {activeChunk.source ?? "unknown"}
                            </span>
                            <span>
                              <strong>Chunk:</strong> #{activeChunk.chunk_index}
                            </span>
                            {typeof activeChunk.score === "number" && (
                              <span>
                                <strong>Similarity:</strong>{" "}
                                {activeChunk.score.toFixed(4)}
                              </span>
                            )}
                          </div>
                          <pre className="inspector-text">{activeChunk.content}</pre>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            );
          })
        )}

        {isQuerying && (
          <div className="msg msg-assistant">
            <div className="msg-card loading-card">
              Searching chunks and generating grounded answer...
            </div>
          </div>
        )}
      </div>

      <form className="chat-form" onSubmit={(e) => void handleSubmit(e)}>
        <input
          type="text"
          className="chat-input"
          placeholder={
            isBackendOnline
              ? "Ask a question about your indexed documents..."
              : "Backend is offline — start FastAPI to query..."
          }
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          disabled={isQuerying}
        />
        <button
          type="submit"
          className="btn-primary"
          disabled={isQuerying || !question.trim()}
        >
          {isQuerying ? "Thinking..." : "Ask"}
        </button>
      </form>
    </section>
  );
}
