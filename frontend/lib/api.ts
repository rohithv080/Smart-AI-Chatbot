/**
 * lib/api.ts — Typed API client for all FastAPI endpoints.
 *
 * All calls go through /api/v1/* which Next.js rewrites to the FastAPI backend.
 * This keeps CORS simple in development and avoids CORS issues in production
 * when fronted by a reverse proxy.
 */

import type {
  Chat,
  ChatResponse,
  Message,
  Source,
} from "@/lib/types";

const BASE = "/api/v1";

// ── Generic helpers ──────────────────────────────────────────────────────────

async function request<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${init?.method ?? "GET"} ${path} → ${res.status}: ${body}`);
  }
  // 204 No Content (e.g. DELETE) — return undefined rather than calling .json() on empty body
  if (res.status === 204 || res.headers.get("content-length") === "0") {
    return undefined as unknown as T;
  }
  return res.json() as Promise<T>;
}

// ── Sources ───────────────────────────────────────────────────────────────────

export const sourcesApi = {
  list: (): Promise<Source[]> => request("/sources/"),

  get: (id: string): Promise<Source> => request(`/sources/${id}`),

  uploadPdf: async (file: File): Promise<Source> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${BASE}/sources/pdf`, { method: "POST", body: form });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },

  ingestUrl: async (url: string, name?: string, maxPages: number = 1): Promise<Source> => {
    const form = new FormData();
    form.append("url", url);
    if (name) form.append("name", name);
    form.append("max_pages", String(maxPages));
    const res = await fetch(`${BASE}/sources/url`, { method: "POST", body: form });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },

  ingestText: async (text: string, name: string): Promise<Source> => {
    const form = new FormData();
    form.append("text", text);
    form.append("name", name);
    const res = await fetch(`${BASE}/sources/text`, { method: "POST", body: form });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },

  delete: (id: string): Promise<void> =>
    request(`/sources/${id}`, { method: "DELETE" }),
};

// ── Chats ─────────────────────────────────────────────────────────────────────

export const chatsApi = {
  list: (sourceId?: string): Promise<Chat[]> =>
    request(`/chats/${sourceId ? `?source_id=${sourceId}` : ""}`),

  get: (id: string): Promise<Chat> => request(`/chats/${id}`),

  create: (sourceId: string, title?: string): Promise<Chat> =>
    request("/chats/", {
      method: "POST",
      body: JSON.stringify({ source_id: sourceId, title: title ?? "New Chat" }),
    }),

  rename: (id: string, title: string): Promise<Chat> =>
    request(`/chats/${id}/title?title=${encodeURIComponent(title)}`, {
      method: "PATCH",
    }),

  delete: (id: string): Promise<void> =>
    request(`/chats/${id}`, { method: "DELETE" }),
};

// ── Messages ──────────────────────────────────────────────────────────────────

export const messagesApi = {
  history: (chatId: string): Promise<Message[]> =>
    request(`/chats/${chatId}/messages`),

  ask: (chatId: string, question: string): Promise<ChatResponse> =>
    request(`/chats/${chatId}/messages`, {
      method: "POST",
      body: JSON.stringify({ question }),
    }),

  /**
   * Stream an answer from the backend using the Fetch Streaming API.
   * Calls `onToken` for each token received.
   * Calls `onDone` when the stream ends.
   * Calls `onError` on any error.
   */
  streamAsk: async (
    chatId: string,
    question: string,
    onToken: (token: string) => void,
    onDone: () => void,
    onError: (err: string) => void,
  ): Promise<void> => {
    // Bypass the Next.js proxy for streaming — proxies buffer the body
    // and break SSE. Hit the backend directly instead.
    // Derive the backend host from the current page's hostname so this works
    // whether accessed via localhost or a LAN IP (e.g. 169.254.x.x).
    const backendHost =
      process.env.NEXT_PUBLIC_API_URL ??
      (typeof window !== "undefined"
        ? `http://${window.location.hostname}:8000`
        : "http://localhost:8000");
    const url = `${backendHost}/api/v1/chats/${chatId}/messages/stream`;
    try {
      const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });

      if (!res.ok || !res.body) {
        onError(`HTTP ${res.status}`);
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          const raw = line.slice(6).trim();
          if (raw === "[DONE]") {
            onDone();
            return;
          }
          try {
            const parsed = JSON.parse(raw) as { token?: string; error?: string };
            if (parsed.error) {
              onError(parsed.error);
              return;
            }
            if (parsed.token) {
              onToken(parsed.token);
            }
          } catch {
            // Ignore malformed lines
          }
        }
      }
      onDone();
    } catch (err) {
      onError(String(err));
    }
  },
};

// ── Telegram ────────────────────────────────────────────────────────────

export interface TelegramLinkResponse {
  linked: boolean;
  bot_username: string;
  message: string;
}

export const telegramApi = {
  /** Save bot_token + bot_username for a chat and register the webhook. */
  link: (
    chatId: string,
    botToken: string,
    botUsername: string,
  ): Promise<TelegramLinkResponse> =>
    request(`/telegram/link/${chatId}`, {
      method: "POST",
      body: JSON.stringify({ bot_token: botToken, bot_username: botUsername }),
    }),

  status: (chatId: string): Promise<{ linked: boolean; bot_username: string | null }> =>
    request(`/telegram/status/${chatId}`),

  unlink: (chatId: string): Promise<void> =>
    request(`/telegram/unlink/${chatId}`, { method: "DELETE" }),
};
