/**
 * components/MessageBubble.tsx
 *
 * Renders a single chat message.
 * - User messages: right-aligned, blue bubble
 * - Assistant messages: left-aligned, dark bubble with markdown rendering
 * - Collapsible "Sources" section shows retrieved chunks with scores
 */
"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ChevronDown, ChevronRight, FileText, Globe, User, Bot } from "lucide-react";
import type { Message, RetrievedChunk } from "@/lib/types";
import { cn, formatDate } from "@/lib/utils";

interface Props {
  message: Message;
  isStreaming?: boolean;
}

export default function MessageBubble({ message, isStreaming }: Props) {
  const [showChunks, setShowChunks] = useState(false);
  const isUser = message.role === "user";
  const chunks: RetrievedChunk[] = message.retrieved_chunks ?? [];

  return (
    <div className={cn("flex gap-3 group", isUser ? "flex-row-reverse" : "flex-row")}>
      {/* Avatar */}
      <div
        className={cn(
          "flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center mt-1",
          isUser ? "bg-blue-600" : "bg-slate-700",
        )}
      >
        {isUser ? (
          <User className="w-4 h-4 text-white" />
        ) : (
          <Bot className="w-4 h-4 text-blue-300" />
        )}
      </div>

      <div className={cn("flex flex-col max-w-[80%]", isUser ? "items-end" : "items-start")}>
        {/* Bubble */}
        <div
          className={cn(
            "px-4 py-3 rounded-2xl text-sm leading-relaxed",
            isUser
              ? "bg-blue-600 text-white rounded-tr-sm"
              : "bg-slate-800 border border-slate-700 rounded-tl-sm",
          )}
        >
          {isUser ? (
            <p>{message.content}</p>
          ) : (
            <div className="prose-chat">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {message.content}
              </ReactMarkdown>
              {isStreaming && (
                <span className="inline-block w-1.5 h-4 bg-blue-400 animate-pulse ml-0.5 align-middle" />
              )}
            </div>
          )}
        </div>

        {/* Retrieved chunks toggle — only for assistant messages */}
        {!isUser && chunks.length > 0 && (
          <div className="mt-2 w-full">
            <button
              onClick={() => setShowChunks((p) => !p)}
              className="flex items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200 transition-colors"
            >
              {showChunks ? (
                <ChevronDown className="w-3 h-3" />
              ) : (
                <ChevronRight className="w-3 h-3" />
              )}
              {chunks.length} source{chunks.length !== 1 ? "s" : ""} retrieved
            </button>

            {showChunks && (
              <div className="mt-2 space-y-2">
                {chunks.map((chunk, i) => (
                  <ChunkCard key={i} chunk={chunk} index={i + 1} />
                ))}
              </div>
            )}
          </div>
        )}

        {/* Timestamp */}
        <p className="text-xs text-slate-600 mt-1 opacity-0 group-hover:opacity-100 transition-opacity">
          {formatDate(message.created_at)}
        </p>
      </div>
    </div>
  );
}

function ChunkCard({ chunk, index }: { chunk: RetrievedChunk; index: number }) {
  const [expanded, setExpanded] = useState(false);
  const preview = chunk.text.length > 150 ? chunk.text.slice(0, 150) + "…" : chunk.text;

  return (
    <div className="bg-slate-900 border border-slate-700 rounded-lg p-3 text-xs">
      <div className="flex items-center justify-between mb-1.5">
        <div className="flex items-center gap-1.5 text-slate-400">
          {chunk.url ? (
            <Globe className="w-3 h-3" />
          ) : (
            <FileText className="w-3 h-3" />
          )}
          <span className="font-medium text-slate-300">
            [{index}]
            {chunk.page ? ` Page ${chunk.page}` : ""}
            {chunk.url ? ` ${new URL(chunk.url).hostname}` : ""}
          </span>
        </div>
        <span className="text-emerald-400 font-mono">
          {(chunk.score * 100).toFixed(0)}%
        </span>
      </div>
      <p className="text-slate-400 leading-relaxed font-mono">
        {expanded ? chunk.text : preview}
      </p>
      {chunk.text.length > 150 && (
        <button
          onClick={() => setExpanded((p) => !p)}
          className="text-blue-400 mt-1 hover:text-blue-300"
        >
          {expanded ? "Show less" : "Show more"}
        </button>
      )}
    </div>
  );
}
