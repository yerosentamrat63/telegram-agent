import React, { useEffect, useRef, useState } from "react";
import { ChatMessage, ToolEvent } from "../lib/api";

interface ChatViewProps {
  messages: ChatMessage[];
  isStreaming: boolean;
  statusText: string | null;
  activeTools: ToolEvent[];
  onSend: (text: string) => void;
}

const QUICK_PROMPTS = [
  "What did I miss?",
  "Extract all links and opportunities from my watchlist",
  "List my unread chats",
  "Schedule a daily digest at 09:00",
];

function renderFormattedText(text: string): React.ReactNode {
  const lines = text.split("\n");
  return lines.map((line, lineIdx) => {
    const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`|https?:\/\/[^\s)]+|t\.me\/[^\s)]+)/g);
    return (
      <React.Fragment key={lineIdx}>
        {parts.map((part, idx) => {
          if (part.startsWith("**") && part.endsWith("**")) {
            return (
              <strong key={idx} className="font-semibold text-tg-text">
                {part.slice(2, -2)}
              </strong>
            );
          }
          if (part.startsWith("`") && part.endsWith("`")) {
            return (
              <code
                key={idx}
                className="rounded bg-black/30 px-1 py-0.5 font-mono text-xs text-sky-300"
              >
                {part.slice(1, -1)}
              </code>
            );
          }
          if (part.startsWith("http://") || part.startsWith("https://") || part.startsWith("t.me/")) {
            const href = part.startsWith("t.me/") ? `https://${part}` : part;
            return (
              <a
                key={idx}
                href={href}
                target="_blank"
                rel="noreferrer"
                className="text-tg-link underline break-all"
              >
                {part}
              </a>
            );
          }
          return <React.Fragment key={idx}>{part}</React.Fragment>;
        })}
        {lineIdx < lines.length - 1 && <br />}
      </React.Fragment>
    );
  });
}

function ToolPills({ tools }: { tools: ToolEvent[] }) {
  if (!tools.length) return null;
  return (
    <div className="mb-2 flex flex-wrap gap-1.5">
      {tools.map((tool, idx) => (
        <span
          key={`${tool.name}-${idx}`}
          className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-[11px] text-tg-hint"
        >
          {tool.running ? (
            <span className="h-2 w-2 animate-pulse rounded-full bg-sky-400" />
          ) : (
            <span className="text-emerald-400">✓</span>
          )}
          <span>{tool.summary || tool.label}</span>
        </span>
      ))}
    </div>
  );
}

export function ChatView({
  messages,
  isStreaming,
  statusText,
  activeTools,
  onSend,
}: ChatViewProps) {
  const [input, setInput] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, activeTools, statusText]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || isStreaming) return;
    setInput("");
    onSend(trimmed);
  };

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <div className="flex-1 overflow-y-auto px-3 py-4 space-y-4">
        {messages.length === 0 && !isStreaming ? (
          <div className="mx-auto mt-8 max-w-md space-y-4 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-tg-accent/20 text-2xl">
              ✨
            </div>
            <div>
              <h2 className="text-base font-semibold">Ask anything about your chats</h2>
              <p className="mt-1 text-xs text-tg-hint">
                Summarize channels, extract links or internships, or tell me when to send scheduled
                digests. Strictly read-only on your Telegram account.
              </p>
            </div>
            <div className="grid gap-2 text-left">
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => onSend(prompt)}
                  className="rounded-xl border border-white/10 bg-tg-secondary px-3.5 py-2.5 text-xs text-tg-text transition hover:border-sky-400/50"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
            >
              <div
                className={`max-w-[90%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                  msg.role === "user"
                    ? "bg-tg-accent text-tg-accentText"
                    : "border border-white/10 bg-tg-secondary text-tg-text"
                }`}
              >
                {msg.role === "assistant" && msg.tool_events && msg.tool_events.length > 0 && (
                  <ToolPills tools={msg.tool_events} />
                )}
                <div>{renderFormattedText(msg.content)}</div>
              </div>
            </div>
          ))
        )}

        {isStreaming && (
          <div className="flex justify-start">
            <div className="max-w-[90%] rounded-2xl border border-white/10 bg-tg-secondary px-3.5 py-2.5 text-xs text-tg-hint">
              <ToolPills tools={activeTools} />
              <div className="flex items-center gap-2">
                <span className="h-2 w-2 animate-ping rounded-full bg-sky-400" />
                <span>{statusText || "Working…"}</span>
              </div>
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <form
        onSubmit={handleSubmit}
        className="border-t border-white/10 bg-tg-secondary/80 p-3 backdrop-blur"
      >
        <div className="flex items-end gap-2">
          <textarea
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSubmit(e);
              }
            }}
            placeholder="Summarize a channel, extract info, or set a schedule…"
            className="max-h-32 flex-1 resize-none rounded-xl border border-white/10 bg-tg-bg px-3.5 py-2.5 text-sm text-tg-text placeholder:text-tg-hint focus:border-sky-400 focus:outline-none"
          />
          <button
            type="submit"
            disabled={isStreaming || !input.trim()}
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-tg-accent text-tg-accentText disabled:opacity-40"
            aria-label="Send message"
          >
            <svg viewBox="0 0 24 24" className="h-4 w-4 fill-current">
              <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
            </svg>
          </button>
        </div>
      </form>
    </div>
  );
}
