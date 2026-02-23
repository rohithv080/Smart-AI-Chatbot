/**
 * app/chat/[chat_id]/page.tsx
 *
 * Dynamic route for individual chat sessions.
 * URL: /chat/[chat_id]
 *
 * Isolation is enforced server-side:
 * the chat_id is passed to ChatInterface which calls the backend,
 * which resolves the source_id from the DB — the client never
 * specifies which collection to query.
 */
import ChatInterface from "@/components/ChatInterface";
import Sidebar from "@/components/Sidebar";

interface Props {
  params: Promise<{ chat_id: string }>;
  searchParams: Promise<{ telegram?: string }>;
}

export default async function ChatPage({ params, searchParams }: Props) {
  const { chat_id } = await params;
  const sp = await searchParams;
  const autoOpenTelegram = sp?.telegram === "true";

  return (
    <div className="flex h-full">
      <Sidebar />
      <main className="flex-1 flex flex-col min-h-0 overflow-hidden">
        <ChatInterface chatId={chat_id} autoOpenTelegram={autoOpenTelegram} />
      </main>
    </div>
  );
}
