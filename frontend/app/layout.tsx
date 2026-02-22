import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Smart AI Chatbot — Multi-Source RAG Platform",
  description:
    "Upload PDFs, URLs, or text and get isolated, document-grounded AI chatbots.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="h-full">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="h-full flex flex-col">{children}</body>
    </html>
  );
}
