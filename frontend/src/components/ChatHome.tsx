import { useState, type FormEvent } from "react";
import { ArrowRightIcon, MenuIcon, PlusIcon, SendIcon } from "./Icons";
import { RingLogo } from "./Logo";

interface ChatHomeProps {
  onSend: (text: string) => void;
  onOpenNewSchedule: () => void;
  onOpenMenu: () => void;
  isStreaming: boolean;
}

const QUICK_PROMPTS: { num: string; text: string; schedule?: boolean }[] = [
  { num: "01", text: "What did I miss?" },
  { num: "02", text: "Extract all links and opportunities from my watchlist" },
  { num: "03", text: "List my unread chats" },
  { num: "04", text: "Schedule a daily digest at 09:00", schedule: true },
];

export function ChatHome({ onSend, onOpenNewSchedule, onOpenMenu, isStreaming }: ChatHomeProps) {
  const [input, setInput] = useState("");

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || isStreaming) return;
    setInput("");
    onSend(trimmed);
  };

  return (
    <div className="screen">
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "28px 20px 0 20px",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <button
            type="button"
            className="icon-btn"
            onClick={onOpenMenu}
            aria-label="Open menu"
          >
            <MenuIcon size={20} />
          </button>
          <h1
            style={{
              margin: 0,
              fontSize: 34,
              fontWeight: 800,
              letterSpacing: "-0.045em",
              lineHeight: 1,
            }}
          >
            Summarizer
          </h1>
        </div>
        <button type="button" className="btn-primary" onClick={onOpenNewSchedule}>
          <PlusIcon size={18} />
          New
        </button>
      </div>

      <div className="scroll-area" style={{ padding: "0 20px" }}>
        <div
          style={{
            minHeight: "100%",
            boxSizing: "border-box",
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            gap: 24,
            padding: "16px 0",
          }}
        >
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <RingLogo size={44} hole="#0F1B16" />
            <h2
              style={{
                margin: 0,
                fontSize: 40,
                fontWeight: 800,
                letterSpacing: "-0.045em",
                lineHeight: 1.02,
              }}
            >
              Ask anything about your chats.
            </h2>
            <p style={{ margin: 0, fontSize: 15, lineHeight: 1.45, color: "var(--mut)" }}>
              Summarize channels, pull out links and internships, or set up scheduled digests.
              Strictly read-only on your Telegram account.
            </p>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {QUICK_PROMPTS.map((prompt) => (
              <button
                key={prompt.num}
                type="button"
                className="quick-card"
                onClick={() => (prompt.schedule ? onOpenNewSchedule() : onSend(prompt.text))}
              >
                <span className="quick-num">{prompt.num}</span>
                <span className="quick-text">{prompt.text}</span>
                <ArrowRightIcon size={18} strokeWidth={2} />
              </button>
            ))}
          </div>
        </div>
      </div>

      <form
        onSubmit={submit}
        style={{ display: "flex", alignItems: "center", gap: 8, margin: "18px 16px calc(24px + env(safe-area-inset-bottom, 0px)) 16px" }}
      >
        <label htmlFor="home-ask" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>
          Ask
        </label>
        <input
          id="home-ask"
          type="text"
          className="input-pill"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Summarize a channel, extract info…"
        />
        <button
          type="submit"
          className="send-btn"
          aria-label="Send"
          disabled={isStreaming || !input.trim()}
        >
          <SendIcon size={22} />
        </button>
      </form>
    </div>
  );
}
