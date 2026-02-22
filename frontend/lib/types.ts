/**
 * lib/types.ts — Shared TypeScript types mirroring backend Pydantic schemas.
 */

export type SourceType = "pdf" | "url" | "text";
export type SourceStatus = "pending" | "processing" | "ready" | "failed";

export interface Source {
  id: string;
  name: string;
  type: SourceType;
  status: SourceStatus;
  origin: string | null;
  error_message: string | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface Chat {
  id: string;
  source_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export type MessageRole = "user" | "assistant" | "system";

export interface RetrievedChunk {
  text: string;
  score: number;
  page: number | null;
  url: string | null;
  chunk_index: number | null;
  token_count: number | null;
}

export interface Message {
  id: string;
  chat_id: string;
  role: MessageRole;
  content: string;
  retrieved_chunks: RetrievedChunk[] | null;
  token_count: number | null;
  created_at: string;
}

export interface ChatResponse {
  answer: string;
  retrieved_chunks: RetrievedChunk[];
  message_id: string;
}
