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
import { Send, Loader2, Info, StopCircle, MessageCircle, X, Unlink, AlertCircle, CheckCircle2 } from "lucide-react";
import { messagesApi, chatsApi, sourcesApi, telegramApi } from "@/lib/api";
import type { Chat, Message, Source } from "@/lib/types";
import MessageBubble from "@/components/MessageBubble";
import { cn } from "@/lib/utils";

interface Props {
  chatId: string;
  autoOpenTelegram?: boolean;
}

export default function ChatInterface({ chatId, autoOpenTelegram = false }: Props) {
  const [chat, setChat] = useState<Chat | null>(null);
  const [source, setSource] = useState<Source | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [streamingContent, setStreamingContent] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // ── Telegram state ──────────────────────────────────────────────────
  const [tgLinked, setTgLinked] = useState(false);
  const [tgBotUsername, setTgBotUsername] = useState<string | null>(null);
  const [showTgModal, setShowTgModal] = useState(false);
  // form fields
  const [tgToken, setTgToken] = useState("");
  const [tgUsername, setTgUsername] = useState("");
  // submit state
  const [tgSubmitting, setTgSubmitting] = useState(false);
  const [tgError, setTgError] = useState<string | null>(null);
  const [tgSuccess, setTgSuccess] = useState<string | null>(null);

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

        // Check Telegram link status
        try {
          const tgStatus = await telegramApi.status(chatId);
          setTgLinked(tgStatus.linked);
          setTgBotUsername(tgStatus.bot_username);
        } catch {
          // Telegram not configured — silently ignore
        }
      } catch (err) {
        setError(String(err));
      }
    })();
  }, [chatId]);

  // ── Auto-open Telegram modal after new chat creation ────────────────────
  useEffect(() => {
    if (autoOpenTelegram) setShowTgModal(true);
  }, [autoOpenTelegram]);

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

  // ── Telegram helpers ───────────────────────────────────────
  const openTgModal = () => {
    setTgToken("");
    setTgUsername("");
    setTgError(null);
    setTgSuccess(null);
    setShowTgModal(true);
  };

  const handleTgSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const token = tgToken.trim();
    const username = tgUsername.trim().replace(/^@/, "");
    if (!token || !username) {
      setTgError("Both fields are required.");
      return;
    }
    setTgSubmitting(true);
    setTgError(null);
    setTgSuccess(null);
    try {
      const result = await telegramApi.link(chatId, token, username);
      setTgLinked(true);
      setTgBotUsername(result.bot_username);
      setTgSuccess(result.message);
      // Close modal after short delay so user sees success
      setTimeout(() => {
        setShowTgModal(false);
        setTgSuccess(null);
      }, 2500);
    } catch (err) {
      setTgError(
        err instanceof Error
          ? err.message.replace(/^API POST.*?: \d+: /, "")
          : String(err),
      );
    } finally {
      setTgSubmitting(false);
    }
  };

  const handleTgUnlink = async () => {
    try {
      await telegramApi.unlink(chatId);
      setTgLinked(false);
      setTgBotUsername(null);
    } catch (err) {
      setError(String(err));
    }
  };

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
          <span className="text-slate-600 text-xs">{source.chunk_count} chunks</span>

          {/* Telegram connect / connected badge */}
          <div className="ml-auto flex items-center gap-2">
            {tgLinked ? (
              <>
                <span className="flex items-center gap-1 text-xs text-sky-400 bg-sky-900/30 border border-sky-700/50 rounded-full px-2 py-0.5">
                  <MessageCircle className="w-3 h-3" />
                  @{tgBotUsername}
                </span>
                <button
                  onClick={handleTgUnlink}
                  className="flex items-center gap-1 text-xs text-slate-500 hover:text-red-400 transition-colors"
                  title="Disconnect Telegram bot"
                >
                  <Unlink className="w-3 h-3" />
                </button>
              </>
            ) : (
              <button
                onClick={openTgModal}
                className="flex items-center gap-1.5 text-xs bg-sky-700/40 hover:bg-sky-700/70 border border-sky-600/50 text-sky-300 rounded-full px-3 py-1 transition-colors"
                title="Link this chat to a Telegram bot"
              >
                <MessageCircle className="w-3 h-3" />
                Link to Telegram
              </button>
            )}
          </div>
        </div>
      )}

      {/* Telegram link modal */}
      {showTgModal && (
        <div className="bg-slate-800 border border-sky-700/60 rounded-xl mx-4 mt-3 p-5 text-sm shadow-xl">
          <div className="flex items-start justify-between gap-2 mb-4">
            <div className="flex items-center gap-2 text-sky-300 font-semibold text-base">
              <MessageCircle className="w-4 h-4" />
              Link to Telegram
            </div>
            <button onClick={() => setShowTgModal(false)} className="text-slate-400 hover:text-white mt-0.5">
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Success banner */}
          {tgSuccess && (
            <div className="flex items-center gap-2 bg-green-900/30 border border-green-700/50 text-green-300 rounded-lg px-3 py-2.5 mb-4 text-xs">
              <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
              {tgSuccess}
            </div>
          )}

          {/* Error banner */}
          {tgError && (
            <div className="flex items-start gap-2 bg-red-900/30 border border-red-700/50 text-red-300 rounded-lg px-3 py-2.5 mb-4 text-xs">
              <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" />
              {tgError}
            </div>
          )}

          {/* How-to steps */}
          <div className="mb-4 space-y-1.5 text-slate-400 text-xs">
            <p className="font-medium text-slate-300 mb-1">How to set up:</p>
            <p>1️⃣ Open Telegram and message <span className="text-sky-400">@BotFather</span></p>
            <p>2️⃣ Send <code className="bg-slate-700 px-1 py-0.5 rounded">/newbot</code> and follow the steps</p>
            <p>3️⃣ Copy the <span className="text-sky-300">bot token</span> and <span className="text-sky-300">username</span> BotFather gives you</p>
            <p>4️⃣ Paste them below and click Connect</p>
          </div>

          <form onSubmit={handleTgSubmit} className="space-y-3">
            <div>
              <label className="block text-xs text-slate-400 mb-1">
                Bot Token <span className="text-red-400">*</span>
              </label>
              <input
                type="text"
                value={tgToken}
                onChange={(e) => setTgToken(e.target.value)}
                placeholder="123456789:AABBccdd..."
                className="w-full bg-slate-900 border border-slate-600 rounded-lg px-3 py-2 text-slate-200 text-xs placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-sky-500 font-mono"
                autoComplete="off"
                spellCheck={false}
              />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">
                Bot Username <span className="text-red-400">*</span>
              </label>
              <input
                type="text"
                value={tgUsername}
                onChange={(e) => setTgUsername(e.target.value)}
                placeholder="@MyDocumentBot"
                className="w-full bg-slate-900 border border-slate-600 rounded-lg px-3 py-2 text-slate-200 text-xs placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-sky-500"
                autoComplete="off"
              />
            </div>
            <button
              type="submit"
              disabled={tgSubmitting || !tgToken.trim() || !tgUsername.trim()}
              className="w-full flex items-center justify-center gap-2 bg-sky-600 hover:bg-sky-500 disabled:opacity-50 disabled:cursor-not-allowed text-white text-xs font-medium py-2.5 rounded-lg transition-colors"
            >
              {tgSubmitting ? (
                <><Loader2 className="w-3.5 h-3.5 animate-spin" /> Connecting…</>
              ) : (
                <><MessageCircle className="w-3.5 h-3.5" /> Connect Bot</>
              )}
            </button>
          </form>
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
