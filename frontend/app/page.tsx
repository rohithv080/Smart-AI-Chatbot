/**
 * app/page.tsx — Landing / Upload page
 */
import SourceUploader from "@/components/SourceUploader";
import Sidebar from "@/components/Sidebar";

export default function HomePage() {
  return (
    <div className="flex h-full">
      <Sidebar />
      <main className="flex-1 flex flex-col items-center justify-center p-8 overflow-auto">
        <div className="max-w-2xl w-full">
          {/* Hero */}
          <div className="text-center mb-10">
            <h1 className="text-4xl font-bold text-white mb-3">
              Smart AI Chatbot
            </h1>
            <p className="text-slate-400 text-lg">
              Upload a document, URL, or text — get an isolated, grounded chatbot
              that answers <em className="text-blue-400 not-italic font-semibold">only</em> from your source.
            </p>
          </div>

          {/* Feature pills */}
          <div className="flex flex-wrap justify-center gap-2 mb-8">
            {[
              "✦ No hallucinations",
              "✦ Per-source isolation",
              "✦ PDF · URL · Text",
              "✦ Streaming answers",
              "✦ Source citations",
            ].map((f) => (
              <span
                key={f}
                className="bg-slate-800 border border-slate-700 text-slate-300 text-xs px-3 py-1 rounded-full"
              >
                {f}
              </span>
            ))}
          </div>

          {/* Upload form */}
          <div className="bg-slate-900 border border-slate-700 rounded-2xl p-6 shadow-2xl">
            <SourceUploader />
          </div>

          {/* Explainer */}
          <div className="mt-8 grid grid-cols-3 gap-4 text-center">
            {[
              {
                step: "01",
                title: "Upload",
                desc: "PDF, URL, or plain text",
              },
              {
                step: "02",
                title: "Process",
                desc: "Chunk → embed → store in isolated vector DB namespace",
              },
              {
                step: "03",
                title: "Chat",
                desc: "Get answers strictly from your document — no guessing",
              },
            ].map((s) => (
              <div key={s.step} className="bg-slate-800/50 rounded-xl p-4">
                <div className="text-blue-500 font-mono text-xs mb-1">{s.step}</div>
                <div className="text-white font-semibold text-sm mb-1">{s.title}</div>
                <div className="text-slate-500 text-xs">{s.desc}</div>
              </div>
            ))}
          </div>
        </div>
      </main>
    </div>
  );
}
