export interface HealthResponse {
  status: string;
  documents_indexed: number;
  embedding_model: string;
  llm_model: string;
}

export interface DocumentInfo {
  source: string;
  chunks: number;
}

export interface DocumentUploadResponse {
  source: string;
  chunks_indexed: number;
  characters: number;
}

export interface DeleteDocumentResponse {
  source: string;
  deleted_chunks: number;
}

export interface SourceChunk {
  id?: string | null;
  chunk_index: number;
  content: string;
  score?: number | null;
  source?: string | null;
  metadata: Record<string, unknown>;
}

export interface QueryRequest {
  question: string;
  top_k?: number | null;
  source_filter?: string | null;
}

export interface QueryResponse {
  answer: string;
  sources: SourceChunk[];
  refused: boolean;
  latency_ms: number;
  retrieval_ms?: number | null;
  generation_ms?: number | null;
  model_used?: string | null;
  fallback_used?: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: SourceChunk[];
  refused?: boolean;
  latency_ms?: number;
  retrieval_ms?: number | null;
  generation_ms?: number | null;
  model_used?: string | null;
  fallback_used?: boolean;
  error?: string;
}
