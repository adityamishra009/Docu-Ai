import { useRef, useState } from "react";
import type { ChangeEvent, DragEvent } from "react";

import { deleteDocument, uploadDocument } from "../services/api";
import type { DocumentInfo } from "../types/rag";

const ALLOWED_EXTENSIONS = [".txt", ".md", ".pdf"];

interface DocumentPanelProps {
  documents: DocumentInfo[];
  isLoading: boolean;
  loadError: string | null;
  onDocumentsChanged: () => Promise<void>;
}

interface Feedback {
  type: "success" | "error";
  message: string;
}

function hasAllowedExtension(filename: string): boolean {
  const lower = filename.toLowerCase();
  return ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

export function DocumentPanel({
  documents,
  isLoading,
  loadError,
  onDocumentsChanged,
}: DocumentPanelProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [deletingSource, setDeletingSource] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<Feedback | null>(null);

  async function handleFile(file: File | undefined) {
    if (!file) return;

    if (!hasAllowedExtension(file.name)) {
      setFeedback({
        type: "error",
        message: `Unsupported file "${file.name}". Use .txt, .md, or .pdf.`,
      });
      return;
    }

    setIsUploading(true);
    setFeedback(null);

    try {
      const res = await uploadDocument(file);
      setFeedback({
        type: "success",
        message: `Indexed "${res.source}" (${res.chunks_indexed} chunks, ${res.characters.toLocaleString()} chars).`,
      });
      await onDocumentsChanged();
    } catch (err) {
      setFeedback({
        type: "error",
        message: err instanceof Error ? err.message : "Upload failed.",
      });
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  }

  function handleInputChange(e: ChangeEvent<HTMLInputElement>) {
    void handleFile(e.target.files?.[0]);
  }

  function handleDragOver(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    if (!isUploading) setIsDragging(true);
  }

  function handleDragLeave(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setIsDragging(false);
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setIsDragging(false);
    if (!isUploading) {
      void handleFile(e.dataTransfer.files?.[0]);
    }
  }

  async function handleDelete(source: string) {
    setDeletingSource(source);
    setFeedback(null);

    try {
      const res = await deleteDocument(source);
      setFeedback({
        type: "success",
        message: `Removed "${res.source}" (${res.deleted_chunks} chunks deleted).`,
      });
      await onDocumentsChanged();
    } catch (err) {
      setFeedback({
        type: "error",
        message: err instanceof Error ? err.message : "Delete failed.",
      });
    } finally {
      setDeletingSource(null);
    }
  }

  return (
    <section className="panel" aria-label="Document Ingestion and Management">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Knowledge Base</h2>
          <p className="panel-subtitle">Upload .txt, .md, or .pdf files</p>
        </div>
        <span className="count-badge">{documents.length}</span>
      </div>

      <div
        className={`dropzone ${isDragging ? "dragging" : ""} ${
          isUploading ? "disabled" : ""
        }`}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onClick={() => !isUploading && fileInputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !isUploading) {
            e.preventDefault();
            fileInputRef.current?.click();
          }
        }}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".txt,.md,.pdf"
          className="sr-only"
          onChange={handleInputChange}
          disabled={isUploading}
        />
        <p className="dropzone-title">
          {isUploading ? "Processing & embedding..." : "Drop a file or click to browse"}
        </p>
        <p className="dropzone-hint">
          Re-uploading a filename replaces its existing chunks
        </p>
      </div>

      {feedback && (
        <div className={`banner ${feedback.type}`} role="status">
          <span>{feedback.message}</span>
          <button
            type="button"
            className="banner-close"
            onClick={() => setFeedback(null)}
            aria-label="Dismiss message"
          >
            ×
          </button>
        </div>
      )}

      {loadError && (
        <div className="banner error" role="alert">
          <span>{loadError}</span>
        </div>
      )}

      <div className="doc-list-header">
        <span>Indexed Documents</span>
      </div>

      <div className="doc-list">
        {isLoading && documents.length === 0 ? (
          <div className="empty-state">Loading documents...</div>
        ) : documents.length === 0 ? (
          <div className="empty-state">
            No documents indexed yet. Upload a file above to start querying.
          </div>
        ) : (
          documents.map((doc) => {
            const isDeleting = deletingSource === doc.source;
            return (
              <div key={doc.source} className="doc-item">
                <div className="doc-info">
                  <span className="doc-name" title={doc.source}>
                    {doc.source}
                  </span>
                  <span className="doc-chunks">
                    {doc.chunks} {doc.chunks === 1 ? "chunk" : "chunks"}
                  </span>
                </div>
                <button
                  type="button"
                  className="btn-danger-ghost"
                  onClick={() => void handleDelete(doc.source)}
                  disabled={isDeleting || isUploading}
                >
                  {isDeleting ? "Deleting..." : "Delete"}
                </button>
              </div>
            );
          })
        )}
      </div>
    </section>
  );
}
