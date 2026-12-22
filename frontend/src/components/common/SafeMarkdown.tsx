import React, { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, Copy } from "lucide-react";

interface SafeMarkdownProps {
  content: string;
  className?: string;
}

/**
 * Rendering Markdown sicuro: `react-markdown` NON interpreta HTML grezzo
 * (nessun rehype-raw), prevenendo injection di <script> o attributi XSS.
 */
export const SafeMarkdown: React.FC<SafeMarkdownProps> = ({ content, className = "" }) => {
  return (
    <div className={`prose-sm max-w-none break-words text-[14px] leading-relaxed text-[#222040] ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          p: ({ children }) => <p className="mb-2 last:mb-0">{children}</p>,
          ul: ({ children }) => <ul className="mb-2 list-disc pl-5 space-y-1 last:mb-0">{children}</ul>,
          ol: ({ children }) => <ol className="mb-2 list-decimal pl-5 space-y-1 last:mb-0">{children}</ol>,
          blockquote: ({ children }) => (
            <blockquote className="my-2 border-l-2 border-[#C0AEFC] bg-[#F7F5FF] px-3 py-1.5 text-[#49446B] rounded-r-lg">
              {children}
            </blockquote>
          ),
          code: ({ className: codeClass, children }) => {
            const match = /language-([\w-]+)/.exec(codeClass || "");
            const raw = String(children).replace(/\n$/, "");
            const isBlock = Boolean(match) || raw.includes("\n");
            if (!isBlock) {
              return (
                <code className="rounded-md bg-[#F1EDFF] px-1.5 py-0.5 font-mono text-[12.5px] text-[#5535CC]">
                  {children}
                </code>
              );
            }
            return <CodeBlock language={match?.[1] || "code"} code={raw} />;
          },
          a: ({ href, children }) => {
            const safeHref =
              href && (href.startsWith("http://") || href.startsWith("https://")) ? href : undefined;
            return safeHref ? (
              <a
                href={safeHref}
                target="_blank"
                rel="noopener noreferrer"
                className="font-medium text-[#6D4BE8] underline hover:text-[#5535CC]"
              >
                {children}
              </a>
            ) : (
              <span>{children}</span>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
};

const CodeBlock: React.FC<{ language: string; code: string }> = ({ language, code }) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // ignore clipboard errors in non-secure contexts
    }
  };

  return (
    <div className="my-2.5 overflow-hidden rounded-xl border border-[#E5E0FA] bg-[#1B1830] text-[#F1EEFF]">
      <div className="flex items-center justify-between border-b border-white/10 px-3 py-1.5 text-[11px] text-[#B6AEDB]">
        <span className="font-mono uppercase tracking-wider">{language}</span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] text-[#D7D1F5] hover:bg-white/10 transition"
          aria-label="Copia codice"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? "Copiato" : "Copia"}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-[12.5px] leading-relaxed">
        <code>{code}</code>
      </pre>
    </div>
  );
};
