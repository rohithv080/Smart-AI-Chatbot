/**
 * components/SourceUploader.tsx
 *
 * Three-tab upload form:
 *   • PDF drop-zone
 *   • URL input
 *   • Raw text paste
 *
 * On successful upload it:
 *   1. Polls /sources/{id} until status == "ready"
 *   2. Auto-creates a new Chat for that source
 *   3. Navigates to /chat/{chat_id}
 */
"use client";

import { useState, useCallback } from "react";
import { useDropzone } from "react-dropzone";
import { useRouter } from "next/navigation";
import {
  FileText,
  Globe,
  AlignLeft,
  Upload,
  Loader2,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import { sourcesApi, chatsApi } from "@/lib/api";
import { pollUntil, cn } from "@/lib/utils";

type Tab = "pdf" | "url" | "text";

export default function SourceUploader() {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("pdf");
  const [url, setUrl] = useState("");
  const [urlName, setUrlName] = useState("");
  const [urlMaxPages, setUrlMaxPages] = useState<number>(1);
  const [text, setText] = useState("");
  const [textName, setTextName] = useState("");
  const [status, setStatus] = useState<"idle" | "uploading" | "processing" | "done" | "error">("idle");
  const [statusMsg, setStatusMsg] = useState("");

  // ── PDF drop ──────────────────────────────────────────────────────────────
  const onDrop = useCallback(
    async (accepted: File[]) => {
      if (!accepted[0]) return;
      await handleSubmit("pdf", accepted[0]);
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: { "application/pdf": [".pdf"] },
    maxFiles: 1,
    disabled: status !== "idle",
  });

  // ── Main handler ──────────────────────────────────────────────────────────
  async function handleSubmit(type: Tab, file?: File) {
    setStatus("uploading");
    setStatusMsg("Uploading…");

    try {
      let source;
      if (type === "pdf" && file) {
        source = await sourcesApi.uploadPdf(file);
      } else if (type === "url") {
        if (!url) { setStatus("error"); setStatusMsg("Please enter a URL."); return; }
        source = await sourcesApi.ingestUrl(url, urlName || undefined, urlMaxPages);
      } else {
        if (!text || !textName) { setStatus("error"); setStatusMsg("Name and text are required."); return; }
        source = await sourcesApi.ingestText(text, textName);
      }

      setStatus("processing");
      const pageLabel = urlMaxPages > 1 ? `Crawling up to ${urlMaxPages} pages` : "Processing document";
      setStatusMsg(`${pageLabel}… this may take a moment.`);

      // Timeout scales with page count: base 90s + 25s per page
      const pollTimeoutMs = Math.max(120_000, 90_000 + urlMaxPages * 25_000);
      let elapsed = 0;
      const progressTimer = setInterval(() => {
        elapsed += 5;
        setStatusMsg(`${pageLabel}… ${elapsed}s elapsed`);
      }, 5_000);

      // Poll until READY
      let ready = false;
      try {
        ready = await pollUntil(async () => {
          const s = await sourcesApi.get(source.id);
          if (s.status === "failed") throw new Error(s.error_message ?? "Ingestion failed.");
          if (s.chunk_count > 0) setStatusMsg(`${pageLabel}… ${elapsed}s elapsed · ${s.chunk_count} chunks so far`);
          return s.status === "ready";
        }, 3_000, pollTimeoutMs);
      } finally {
        clearInterval(progressTimer);
      }

      if (!ready) {
        const minutes = Math.ceil(pollTimeoutMs / 60_000);
        throw new Error(`Processing timed out after ${minutes} minutes. The server may still be crawling — check the sidebar in a moment and refresh.`);
      }

      setStatusMsg("Creating chat session…");
      const chat = await chatsApi.create(source.id, source.name);

      setStatus("done");
      setStatusMsg("Ready! Redirecting…");
      setTimeout(() => router.push(`/chat/${chat.id}`), 600);
    } catch (err) {
      setStatus("error");
      setStatusMsg(err instanceof Error ? err.message : String(err));
    }
  }

  // ── Render ────────────────────────────────────────────────────────────────
  if (status !== "idle") {
    return (
      <div className="flex flex-col items-center justify-center gap-4 p-8">
        {status === "uploading" || status === "processing" ? (
          <Loader2 className="w-12 h-12 text-blue-400 animate-spin" />
        ) : status === "done" ? (
          <CheckCircle2 className="w-12 h-12 text-emerald-400" />
        ) : (
          <AlertCircle className="w-12 h-12 text-red-400" />
        )}
        <p className="text-slate-300 text-center max-w-sm">{statusMsg}</p>
        {status === "error" && (
          <button
            onClick={() => { setStatus("idle"); setStatusMsg(""); }}
            className="text-sm text-blue-400 underline"
          >
            Try again
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="w-full max-w-xl mx-auto">
      {/* Tabs */}
      <div className="flex gap-1 bg-slate-800 rounded-xl p-1 mb-6">
        {(["pdf", "url", "text"] as Tab[]).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={cn(
              "flex-1 flex items-center justify-center gap-2 py-2 px-3 rounded-lg text-sm font-medium transition-all",
              tab === t
                ? "bg-blue-600 text-white shadow"
                : "text-slate-400 hover:text-slate-200",
            )}
          >
            {t === "pdf" && <FileText className="w-4 h-4" />}
            {t === "url" && <Globe className="w-4 h-4" />}
            {t === "text" && <AlignLeft className="w-4 h-4" />}
            {t.toUpperCase()}
          </button>
        ))}
      </div>

      {/* PDF Tab */}
      {tab === "pdf" && (
        <div
          {...getRootProps()}
          className={cn(
            "border-2 border-dashed rounded-xl p-10 text-center cursor-pointer transition-colors",
            isDragActive
              ? "border-blue-500 bg-blue-900/20"
              : "border-slate-600 hover:border-slate-400 bg-slate-800/40",
          )}
        >
          <input {...getInputProps()} />
          <Upload className="w-10 h-10 text-slate-400 mx-auto mb-3" />
          <p className="text-slate-300 font-medium">
            {isDragActive ? "Drop your PDF here" : "Drag & drop a PDF, or click to browse"}
          </p>
          <p className="text-slate-500 text-sm mt-1">Max 50 MB</p>
        </div>
      )}

      {/* URL Tab */}
      {tab === "url" && (
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-300 mb-1">
              URL *
            </label>
            <input
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://example.com/article"
              className="w-full bg-slate-800 border border-slate-600 rounded-lg px-4 py-2.5 text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-300 mb-1">
              Display Name (optional)
            </label>
            <input
              type="text"
              value={urlName}
              onChange={(e) => setUrlName(e.target.value)}
              placeholder="My Website Source"
              className="w-full bg-slate-800 border border-slate-600 rounded-lg px-4 py-2.5 text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-300 mb-1">
              Pages to scrape
              <span className="text-slate-500 font-normal ml-2 text-xs">(follows same-domain links)</span>
            </label>
            <div className="grid grid-cols-6 gap-1.5">
              {[1, 5, 10, 20, 50, 100].map((n) => (
                <button
                  key={n}
                  type="button"
                  onClick={() => setUrlMaxPages(n)}
                  className={cn(
                    "py-2 rounded-lg text-sm font-medium border transition-colors",
                    urlMaxPages === n
                      ? "bg-blue-600 border-blue-500 text-white"
                      : "bg-slate-800 border-slate-600 text-slate-300 hover:border-slate-400",
                  )}
                >
                  {n === 1 ? "1" : n}
                </button>
              ))}
            </div>
            <p className="text-slate-500 text-xs mt-1.5">
              {urlMaxPages === 1
                ? "Single page only"
                : `Up to ${urlMaxPages} pages will be crawled and combined`}
            </p>
          </div>
          <button
            onClick={() => handleSubmit("url")}
            disabled={!url}
            className="w-full bg-blue-600 hover:bg-blue-500 disabled:opacity-40 text-white font-semibold py-2.5 rounded-lg transition-colors"
          >
            {urlMaxPages === 1 ? "Scrape & Create Chatbot" : `Crawl ${urlMaxPages} pages & Create Chatbot`}
          </button>
        </div>
      )}

      {/* Text Tab */}
      {tab === "text" && (
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-300 mb-1">
              Source Name *
            </label>
            <input
              type="text"
              value={textName}
              onChange={(e) => setTextName(e.target.value)}
              placeholder="My Document"
              className="w-full bg-slate-800 border border-slate-600 rounded-lg px-4 py-2.5 text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-300 mb-1">
              Paste Text *
            </label>
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Paste your text here (minimum 50 characters)…"
              rows={8}
              className="w-full bg-slate-800 border border-slate-600 rounded-lg px-4 py-2.5 text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500 resize-none font-mono text-sm"
            />
            <p className="text-slate-500 text-xs mt-1">{text.length} characters</p>
          </div>
          <button
            onClick={() => handleSubmit("text")}
            disabled={text.length < 50 || !textName}
            className="w-full bg-blue-600 hover:bg-blue-500 disabled:opacity-40 text-white font-semibold py-2.5 rounded-lg transition-colors"
          >
            Create Chatbot from Text
          </button>
        </div>
      )}
    </div>
  );
}
