import { useEffect, useRef, useState } from "react";
import type { ThreadSummary } from "../lib/api";
import { formatHistoryDate } from "../lib/format";
import { MenuIcon } from "./Icons";

interface HistoryProps {
  threads: ThreadSummary[];
  onOpenMenu: () => void;
  onOpenThread: (threadId: string) => void;
  onClearAll: () => Promise<void>;
}

export function History({ threads, onOpenMenu, onOpenThread, onClearAll }: HistoryProps) {
  const [confirming, setConfirming] = useState(false);
  const [clearing, setClearing] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const handleClear = async () => {
    if (!threads.length || clearing) return;
    if (!confirming) {
      setConfirming(true);
      timerRef.current = window.setTimeout(() => setConfirming(false), 3000);
      return;
    }
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    setConfirming(false);
    setClearing(true);
    try {
      await onClearAll();
    } finally {
      setClearing(false);
    }
  };

  return (
    <div className="screen">
      <div style={{ padding: "20px 20px 0 20px" }}>
        <button type="button" className="icon-btn" onClick={onOpenMenu} aria-label="Open menu">
          <MenuIcon size={20} />
        </button>
      </div>

      <div
        style={{
          display: "flex",
          alignItems: "flex-end",
          justifyContent: "space-between",
          padding: "14px 20px 0 20px",
        }}
      >
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <span className="eyebrow eyebrow-wide">Past answers</span>
          <h1
            style={{
              margin: 0,
              fontSize: 38,
              fontWeight: 800,
              letterSpacing: "-0.045em",
              lineHeight: 1,
            }}
          >
            History
          </h1>
        </div>
        <button
          type="button"
          onClick={handleClear}
          disabled={!threads.length || clearing}
          style={{
            height: 40,
            padding: "0 16px",
            border: `1px solid ${confirming ? "var(--bad)" : "var(--line)"}`,
            borderRadius: 20,
            background: "transparent",
            color: confirming ? "var(--bad)" : "var(--mut)",
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 11,
            fontWeight: 700,
            letterSpacing: "0.1em",
            textTransform: "uppercase",
            cursor: threads.length ? "pointer" : "default",
            opacity: threads.length ? 1 : 0.5,
          }}
        >
          {clearing ? "Clearing…" : confirming ? "Sure?" : "Clear"}
        </button>
      </div>

      <div
        className="scroll-area no-scrollbar"
        style={{ display: "flex", flexDirection: "column", gap: 10, padding: "14px 20px 24px 20px" }}
      >
        {threads.length === 0 ? (
          <p
            style={{
              margin: "40px 0 0 0",
              textAlign: "center",
              fontSize: 14,
              lineHeight: 1.5,
              color: "var(--mut)",
            }}
          >
            No past answers yet. Start a chat and it will show up here.
          </p>
        ) : (
          threads.map((thread) => (
            <button
              key={thread.id}
              type="button"
              className="hist-card anim-rise"
              onClick={() => onOpenThread(thread.id)}
            >
              <span className="hist-meta">
                <span>{formatHistoryDate(thread.updated_at)}</span>
                <span style={{ color: thread.source === "schedule" ? "var(--ok)" : "var(--mut)" }}>
                  {thread.source === "schedule" ? "Digest" : "Chat"}
                </span>
              </span>
              <span className="hist-title">{thread.title}</span>
              <span className="hist-preview">
                {thread.source === "schedule" ? "Automated digest" : "Conversation"} ·{" "}
                {thread.message_count} message{thread.message_count === 1 ? "" : "s"}
              </span>
            </button>
          ))
        )}
      </div>
    </div>
  );
}
