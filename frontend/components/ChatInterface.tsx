/**
 * components/ChatInterface.tsx
 *
 * Full chat UI for a single chat session.
 * - Loads message history on mount
 * - Streams answers from the backend via SSE
 * - Shows a sticky input bar at the bottom
 * - Source info banner at the top for context clarity
 */
"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { Send, Loader2, Info, StopCircle } from "lucide-react";
import { messagesApi, chatsApi, sourcesApi } from "@/lib/api";
import type { Chat, Message, Source } from "@/lib/types";
import MessageBubble from "@/components/MessageBubble";
import { cn } from "@/lib/utils";

interface Props {
  chatId: string;
}

export default function ChatInterface({ chatId }: Props) {
  const [chat, setChat] = useState<Chat | null>(null);
  const [source, setSource] = useState<Source | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [streamingContent, setStreamingContent] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<boolean>(false);

  // ── Load chat + source + history ─────────────────────────────────────────
  useEffect(() => {
    (async () => {
      try {
        const [chatData, history] = await Promise.all([
          chatsApi.get(chatId),
          messagesApi.history(chatId),
        ]);
        setChat(chatData);
        setMessages(history);

        const src = await sourcesApi.get(chatData.source_id);
        setSource(src);
      } catch (err) {
        setError(String(err));
      }
    })();
  }, [chatId]);

  // ── Auto-scroll to bottom ─────────────────────────────────────────────────
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingContent]);

  // ── Send message ──────────────────────────────────────────────────────────
  const handleSend = useCallback(async () => {
    const question = input.trim();
    if (!question || isLoading || isStreaming) return;

    setInput("");
    setError(null);
    abortRef.current = false;

    // Optimistically add user message
    const tempUserMsg: Message = {
      id: crypto.randomUUID(),
      chat_id: chatId,
      role: "user",
      content: question,
      retrieved_chunks: null,
      token_count: null,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, tempUserMsg]);
    setIsStreaming(true);
    setStreamingContent("");

    let fullContent = "";

    await messagesApi.streamAsk(
      chatId,
      question,
      (token) => {
        if (abortRef.current) return;
        fullContent += token;
        setStreamingContent(fullContent);
      },
      async () => {
        // Stream finished — immediately show the streamed answer in state
        // so nothing disappears while we wait for the DB to commit.
        const tempAsstMsg: Message = {
          id: crypto.randomUUID(),
          chat_id: chatId,
          role: "assistant",
          content: fullContent || "I don't know based on the provided document.",
          retrieved_chunks: null,
          token_count: null,
          created_at: new Date().toISOString(),
        };
        setIsStreaming(false);
        setStreamingContent("");
        // Add assistant message optimistically — will be replaced by reload
        setMessages((prev) => [...prev, tempAsstMsg]);

        // Give the backend a moment to commit the turn, then reload for real IDs/chunks
        await new Promise((r) => setTimeout(r, 600));
        try {
          const history = await messagesApi.history(chatId);
          setMessages(history);
        } catch {
          // Keep the optimistic messages on failure
        }
      },
      (err) => {
        setIsStreaming(false);
        setStreamingContent("");
        setError(err);
        // Keep the optimistic user message visible so user can see what they asked
      },
    );
  }, [chatId, input, isLoading, isStreaming]);

  // ── Keyboard shortcuts ────────────────────────────────────────────────────
  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  }

  const sourceTypeLabel = source?.type.toUpperCase() ?? "";
  const sourceColor =
    source?.type === "pdf"
      ? "text-orange-400"
      : source?.type === "url"
        ? "text-blue-400"
        : "text-emerald-400";

  return (
    <div className="flex flex-col h-full">
      {/* Source info banner */}
      {source && (
        <div className="flex items-center gap-2 px-4 py-2.5 bg-slate-800/60 border-b border-slate-700 text-sm">
          <Info className="w-4 h-4 text-slate-400 flex-shrink-0" />
          <span className="text-slate-400">Chatting with:</span>
          <span className={cn("font-semibold truncate", sourceColor)}>
            {source.name}
          </span>
          <span className="text-slate-600 text-xs">[{sourceTypeLabel}]</span>
          <span className="text-slate-600 text-xs ml-auto">
            {source.chunk_count} chunks
          </span>
        </div>
      )}

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-4 py-6 space-y-6">
        {messages.length === 0 && !isStreaming && (
          <div className="flex flex-col items-center justify-center h-full text-center gap-3 text-slate-500">
            <div className="w-16 h-16 bg-slate-800 rounded-2xl flex items-center justify-center mb-2">
              <Send className="w-7 h-7 text-slate-600" />
            </div>
            <p className="font-medium text-slate-300">
              Ask anything about this document
            </p>
            <p className="text-sm max-w-xs">
              Answers are grounded strictly in the uploaded content.
              If the answer isn&apos;t in the document, I&apos;ll say so.
            </p>
          </div>
        )}

        {messages.map((msg) => (
          <MessageBubble key={msg.id} message={msg} />
        ))}

        {/* Streaming bubble */}
        {isStreaming && streamingContent && (
          <MessageBubble
            message={{
              id: "streaming",
              chat_id: chatId,
              role: "assistant",
              content: streamingContent,
              retrieved_chunks: null,
              token_count: null,
              created_at: new Date().toISOString(),
            }}
            isStreaming
          />
        )}

        {isStreaming && !streamingContent && (
          <div className="flex gap-3">
            <div className="w-8 h-8 rounded-full bg-slate-700 flex items-center justify-center">
              <Loader2 className="w-4 h-4 text-blue-300 animate-spin" />
            </div>
            <div className="bg-slate-800 border border-slate-700 rounded-2xl rounded-tl-sm px-4 py-3">
              <div className="flex gap-1 items-center h-4">
                {[0, 1, 2].map((i) => (
                  <span
                    key={i}
                    className="w-1.5 h-1.5 bg-slate-500 rounded-full animate-bounce"
                    style={{ animationDelay: `${i * 150}ms` }}
                  />
                ))}
              </div>
            </div>
          </div>
        )}

        {error && (
          <div className="bg-red-900/20 border border-red-800 text-red-300 text-sm px-4 py-3 rounded-lg">
            {error}
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Input bar */}
      <div className="border-t border-slate-700 bg-slate-900 px-4 py-3">
        <div className="flex gap-3 items-end">
          <textarea
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask a question about this document…"
            rows={1}
            className={cn(
              "flex-1 bg-slate-800 border border-slate-600 rounded-xl px-4 py-2.5",
              "text-slate-200 placeholder-slate-500 text-sm leading-relaxed",
              "focus:outline-none focus:ring-2 focus:ring-blue-500",
              "resize-none overflow-hidden",
              "max-h-40",
            )}
            style={{ height: "auto" }}
            onInput={(e) => {
              const el = e.currentTarget;
              el.style.height = "auto";
              el.style.height = `${el.scrollHeight}px`;
            }}
          />

          {isStreaming ? (
            <button
              onClick={() => { abortRef.current = true; setIsStreaming(false); setStreamingContent(""); }}
              className="flex-shrink-0 w-10 h-10 bg-red-600 hover:bg-red-500 rounded-xl flex items-center justify-center transition-colors"
              title="Stop generation"
            >
              <StopCircle className="w-5 h-5 text-white" />
            </button>
          ) : (
            <button
              onClick={handleSend}
              disabled={!input.trim() || isLoading}
              className={cn(
                "flex-shrink-0 w-10 h-10 rounded-xl flex items-center justify-center transition-colors",
                input.trim()
                  ? "bg-blue-600 hover:bg-blue-500 text-white"
                  : "bg-slate-700 text-slate-500 cursor-not-allowed",
              )}
            >
              {isLoading ? (
                <Loader2 className="w-5 h-5 animate-spin" />
              ) : (
                <Send className="w-4 h-4" />
              )}
            </button>
          )}
        </div>
        <p className="text-slate-600 text-xs mt-2 text-center">
          ↵ Send · Shift+↵ New line · Answers grounded only in the uploaded document
        </p>
      </div>
    </div>
  );
}
