import type { ReactNode } from "react";

interface Props {
  format: string; // the raw submitted format key/custom platform string
  draft: string;
}

export type Kind = "linkedin" | "twitter" | "technical" | "generic";

// Exported so demo.ts can pick format-appropriate cached content using the
// exact same platform-detection rule the real card uses to pick a
// template -- keeps the two from silently drifting apart.
export function detectKind(format: string): Kind {
  const f = format.toLowerCase();
  if (f.includes("linkedin")) return "linkedin";
  if (f.includes("twitter") || f === "x" || f.includes("x/twitter") || f.includes("tweet")) return "twitter";
  if (f.includes("technical") || f.includes("markdown")) return "technical";
  return "generic";
}

// Splits a thread-style draft into one block per tweet -- only when
// EVERY paragraph is numbered ("1/", "2)", ...), so a single post that
// happens to contain a number somewhere doesn't get sliced apart.
function splitThread(draft: string): string[] {
  const paragraphs = draft
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean);
  const numbered = paragraphs.filter((p) => /^\d+[/).]\s?/.test(p));
  if (numbered.length >= 2 && numbered.length === paragraphs.length) return paragraphs;
  return [draft.trim()];
}

// Deliberately not a full Markdown renderer (and deliberately not
// dangerouslySetInnerHTML) -- just enough of the subset formats.py's
// "technical" writer_brief actually asks for (## headers, `inline code`,
// fenced code blocks, "- " bullets) to make a Technical Markdown draft
// look like a rendered document instead of a wall of literal "##"s.
function renderMarkdownLite(text: string): ReactNode[] {
  const lines = text.split("\n");
  const blocks: ReactNode[] = [];
  let inCode = false;
  let codeBuffer: string[] = [];
  let key = 0;

  function flushCode() {
    if (codeBuffer.length > 0) {
      blocks.push(
        <pre
          key={key++}
          className="rounded-lg bg-black/50 border border-zinc-800 p-3 overflow-x-auto text-[12px] font-mono text-emerald-300 my-2"
        >
          {codeBuffer.join("\n")}
        </pre>,
      );
      codeBuffer = [];
    }
  }

  function renderInline(line: string) {
    const parts = line.split(/(`[^`]+`)/g);
    return parts.map((part, i) =>
      part.startsWith("`") && part.endsWith("`") ? (
        <code key={i} className="px-1 py-0.5 rounded bg-zinc-800 text-emerald-300 font-mono text-[12px]">
          {part.slice(1, -1)}
        </code>
      ) : (
        <span key={i}>{part}</span>
      ),
    );
  }

  for (const line of lines) {
    if (line.trim().startsWith("```")) {
      if (inCode) {
        flushCode();
        inCode = false;
      } else {
        inCode = true;
      }
      continue;
    }
    if (inCode) {
      codeBuffer.push(line);
      continue;
    }
    if (/^##\s+/.test(line)) {
      blocks.push(
        <h3 key={key++} className="text-[15px] font-semibold text-zinc-100 mt-4 mb-1.5 first:mt-0">
          {line.replace(/^##\s+/, "")}
        </h3>,
      );
    } else if (/^#\s+/.test(line)) {
      blocks.push(
        <h2 key={key++} className="text-lg font-bold text-zinc-100 mt-4 mb-1.5 first:mt-0">
          {line.replace(/^#\s+/, "")}
        </h2>,
      );
    } else if (/^[-*]\s+/.test(line)) {
      blocks.push(
        <li key={key++} className="text-sm text-zinc-300 ml-4 list-disc leading-relaxed">
          {renderInline(line.replace(/^[-*]\s+/, ""))}
        </li>,
      );
    } else if (line.trim() === "") {
      blocks.push(<div key={key++} className="h-2" />);
    } else {
      blocks.push(
        <p key={key++} className="text-sm text-zinc-200 leading-relaxed">
          {renderInline(line)}
        </p>,
      );
    }
  }
  flushCode();
  return blocks;
}

function Avatar({ className, children }: { className: string; children: ReactNode }) {
  return (
    <div className={`h-11 w-11 rounded-full flex items-center justify-center font-semibold text-sm shrink-0 ${className}`}>
      {children}
    </div>
  );
}

function LinkedInCard({ draft }: { draft: string }) {
  return (
    <div className="rounded-xl bg-zinc-50 text-zinc-900 border border-zinc-300 overflow-hidden shadow-lg shadow-black/20">
      <div className="flex items-start gap-3 px-4 pt-4 pb-3">
        <Avatar className="bg-gradient-to-br from-[#0a66c2] to-sky-400 text-white">You</Avatar>
        <div className="min-w-0 flex-1">
          <p className="text-[13.5px] font-semibold text-zinc-900 leading-tight">Your Name</p>
          <p className="text-[11.5px] text-zinc-500 leading-tight mt-0.5">Generated with Contentloop</p>
          <p className="text-[11px] text-zinc-500 leading-tight mt-0.5">Just now · 🌐</p>
        </div>
        <span className="text-zinc-400 text-lg leading-none">⋯</span>
      </div>
      <div className="px-4 pb-4">
        <p className="whitespace-pre-wrap text-[14px] leading-relaxed">{draft}</p>
      </div>
      <div className="flex items-center justify-between px-4 py-2.5 border-t border-zinc-200 text-zinc-500 text-[12.5px]">
        <span>👍 Like</span>
        <span>💬 Comment</span>
        <span>🔁 Repost</span>
        <span>📤 Send</span>
      </div>
    </div>
  );
}

function XCard({ draft }: { draft: string }) {
  const tweets = splitThread(draft);
  return (
    <div className="rounded-xl bg-black border border-zinc-800 overflow-hidden">
      {tweets.map((tweet, i) => (
        <div key={i} className="flex gap-3 px-4 py-3.5">
          <div className="flex flex-col items-center shrink-0">
            <Avatar className="bg-gradient-to-br from-zinc-600 to-zinc-400 text-white text-xs h-9 w-9">You</Avatar>
            {i < tweets.length - 1 && <div className="w-px flex-1 bg-zinc-800 mt-1.5" />}
          </div>
          <div className="min-w-0 flex-1 pb-1">
            <div className="flex items-center gap-1.5 text-[13px]">
              <span className="font-semibold text-white">Your Name</span>
              <span className="text-zinc-500">@you · now</span>
            </div>
            <p className="whitespace-pre-wrap text-[14px] text-zinc-100 leading-relaxed mt-0.5">{tweet}</p>
            <div className="flex items-center gap-6 mt-2.5 text-zinc-500 text-[12px]">
              <span>💬</span>
              <span>🔁</span>
              <span>❤️</span>
              <span>📊</span>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

function TechnicalCard({ draft }: { draft: string }) {
  return (
    <div className="rounded-xl bg-zinc-950 border border-zinc-800 overflow-hidden">
      <div className="flex items-center gap-2 px-4 py-2.5 border-b border-zinc-800 bg-zinc-900/60">
        <span className="h-2.5 w-2.5 rounded-full bg-red-500/70" />
        <span className="h-2.5 w-2.5 rounded-full bg-amber-500/70" />
        <span className="h-2.5 w-2.5 rounded-full bg-emerald-500/70" />
        <span className="ml-2 text-[11px] text-zinc-500 font-mono">draft.md</span>
      </div>
      <div className="px-5 py-4">{renderMarkdownLite(draft)}</div>
    </div>
  );
}

function GenericCard({ format, draft }: { format: string; draft: string }) {
  return (
    <div className="rounded-xl bg-zinc-900/60 border border-zinc-800 overflow-hidden">
      <div className="flex items-center gap-3 px-4 pt-4 pb-3">
        <Avatar className="bg-gradient-to-br from-violet-500 to-fuchsia-500 text-white text-xs h-10 w-10">You</Avatar>
        <div>
          <p className="text-[13px] font-semibold text-zinc-100">Your Name</p>
          <p className="text-[11px] text-zinc-500">{format} · Just now</p>
        </div>
      </div>
      <div className="px-4 pb-4">
        <p className="whitespace-pre-wrap text-sm text-zinc-200 leading-relaxed">{draft}</p>
      </div>
    </div>
  );
}

export default function PostPreviewCard({ format, draft }: Props) {
  const kind = detectKind(format);
  return (
    <div className="max-h-[34rem] overflow-y-auto rounded-xl">
      {kind === "linkedin" && <LinkedInCard draft={draft} />}
      {kind === "twitter" && <XCard draft={draft} />}
      {kind === "technical" && <TechnicalCard draft={draft} />}
      {kind === "generic" && <GenericCard format={format} draft={draft} />}
    </div>
  );
}
