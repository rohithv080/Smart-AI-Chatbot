/**
 * components/Sidebar.tsx
 *
 * Left sidebar: displays all chats grouped by source.
 * Supports creating new chats, deleting chats, and navigating between them.
 */
"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useParams } from "next/navigation";
import {
  Plus,
  MessageSquare,
  Trash2,
  FileText,
  Globe,
  AlignLeft,
  ChevronDown,
  ChevronRight,
  Home,
} from "lucide-react";
import { sourcesApi, chatsApi } from "@/lib/api";
import type { Chat, Source } from "@/lib/types";
import { cn, truncate } from "@/lib/utils";

interface SourceGroup {
  source: Source;
  chats: Chat[];
  expanded: boolean;
}

export default function Sidebar() {
  const router = useRouter();
  const params = useParams();
  const activeChatId = params?.chat_id as string | undefined;

  const [groups, setGroups] = useState<SourceGroup[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadData();
  }, []);

  async function loadData() {
    setError(null);
    setLoading(true);
    try {
      const [sources, allChats] = await Promise.all([
        sourcesApi.list(),
        chatsApi.list(),
      ]);

      const g: SourceGroup[] = sources
        .filter((s) => s.status === "ready")
        .map((source) => ({
          source,
          chats: allChats.filter((c) => c.source_id === source.id),
          expanded: true,
        }));

      setGroups(g);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load data");
    } finally {
      setLoading(false);
    }
  }

  async function handleNewChat(sourceId: string, sourceName: string) {
    const chat = await chatsApi.create(sourceId, `Chat with ${truncate(sourceName, 30)}`);
    await loadData();
    router.push(`/chat/${chat.id}?telegram=true`);
  }

  async function handleDeleteChat(chatId: string, e: React.MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    await chatsApi.delete(chatId);
    await loadData();
    if (activeChatId === chatId) {
      router.push("/");
    }
  }

  function toggleGroup(sourceId: string) {
    setGroups((prev) =>
      prev.map((g) =>
        g.source.id === sourceId ? { ...g, expanded: !g.expanded } : g,
      ),
    );
  }

  const sourceIcon = (type: Source["type"]) => {
    if (type === "pdf") return <FileText className="w-3.5 h-3.5" />;
    if (type === "url") return <Globe className="w-3.5 h-3.5" />;
    return <AlignLeft className="w-3.5 h-3.5" />;
  };

  return (
    <aside className="w-64 flex-shrink-0 bg-slate-900 border-r border-slate-800 flex flex-col h-full">
      {/* Header */}
      <div className="p-4 border-b border-slate-800">
        <Link href="/" className="flex items-center gap-2 text-white font-bold text-lg">
          <Home className="w-5 h-5 text-blue-400" />
          Smart AI Chat
        </Link>
        <p className="text-slate-500 text-xs mt-0.5">Multi-source RAG platform</p>
      </div>

      {/* New Source CTA */}
      <div className="p-3 border-b border-slate-800">
        <Link
          href="/"
          className="flex items-center justify-center gap-2 w-full bg-blue-600 hover:bg-blue-500 text-white text-sm font-medium py-2 px-3 rounded-lg transition-colors"
        >
          <Plus className="w-4 h-4" />
          Upload New Source
        </Link>
      </div>

      {/* Chat List */}
      <nav className="flex-1 overflow-y-auto p-2 space-y-1">
        {loading && (
          <div className="flex items-center justify-center py-8">
            <div className="w-4 h-4 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
          </div>
        )}

        {!loading && error && (
          <div className="flex flex-col items-center gap-2 py-6 px-3">
            <p className="text-red-400 text-xs text-center">
              Could not reach server
            </p>
            <button
              onClick={loadData}
              className="text-xs text-blue-400 hover:text-blue-300 underline"
            >
              Retry
            </button>
          </div>
        )}

        {!loading && !error && groups.length === 0 && (
          <p className="text-slate-500 text-xs text-center py-6">
            No sources yet. Upload a document to get started.
          </p>
        )}

        {groups.map(({ source, chats, expanded }) => (
          <div key={source.id} className="mb-1">
            {/* Source header */}
            <button
              onClick={() => toggleGroup(source.id)}
              className="flex items-center gap-2 w-full px-2 py-1.5 rounded-lg hover:bg-slate-800 text-left"
            >
              <span className="text-slate-400">{sourceIcon(source.type)}</span>
              <span className="flex-1 text-xs font-semibold text-slate-300 truncate">
                {truncate(source.name, 22)}
              </span>
              <span className="text-slate-600">
                {expanded ? (
                  <ChevronDown className="w-3 h-3" />
                ) : (
                  <ChevronRight className="w-3 h-3" />
                )}
              </span>
            </button>

            {/* Chats for this source */}
            {expanded && (
              <div className="ml-4 mt-0.5 space-y-0.5">
                {chats.map((chat) => (
                  <Link
                    key={chat.id}
                    href={`/chat/${chat.id}`}
                    className={cn(
                      "flex items-center gap-2 px-2 py-1.5 rounded-lg text-xs group/item transition-colors",
                      activeChatId === chat.id
                        ? "bg-blue-600/20 text-blue-300"
                        : "text-slate-400 hover:bg-slate-800 hover:text-slate-200",
                    )}
                  >
                    <MessageSquare className="w-3.5 h-3.5 flex-shrink-0" />
                    <span className="flex-1 truncate">{chat.title}</span>
                    <button
                      onClick={(e) => handleDeleteChat(chat.id, e)}
                      className="opacity-0 group-hover/item:opacity-100 text-slate-500 hover:text-red-400 transition-all"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </Link>
                ))}

                {/* New chat for this source */}
                <button
                  onClick={() => handleNewChat(source.id, source.name)}
                  className="flex items-center gap-2 px-2 py-1.5 rounded-lg text-xs text-slate-500 hover:text-blue-400 hover:bg-slate-800 w-full transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" />
                  New chat
                </button>
              </div>
            )}
          </div>
        ))}
      </nav>

      {/* Footer */}
      <div className="p-3 border-t border-slate-800">
        <p className="text-slate-600 text-xs text-center">
          Answers grounded in your documents
        </p>
      </div>
    </aside>
  );
}
