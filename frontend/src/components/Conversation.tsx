import { useEffect, useRef, useState, type FormEvent } from "react";
import type { ChatMessage, ToolEvent } from "../lib/api";
import { AnswerContent } from "./Answer";
import {
  CalendarIcon,
  CheckIcon,
  CopyIcon,
  MenuIcon,
  PlusIcon,
  RefreshIcon,
  SendIcon,
  StopIcon,
} from "./Icons";
import { Orb } from "./Logo";

interface ConversationProps {
  messages: ChatMessage[];
  isStreaming: boolean;
  statusText: string | null;
  activeTools: ToolEvent[];
  streamingText: string;
  onSend: (text: string) => void;
  onStop: () => void;
  onNewChat: () => void;
  onOpenMenu: () => void;
  onRegenerate: () => void;
  onScheduleDaily: () => void;
}

function toolRowParts(tool: ToolEvent): [string, string] {
  const summary = (tool.summary || "").trim();
  if (summary) {
    const colon = summary.indexOf(":");
    if (colon > 0) {
      return [summary.slice(0, colon), summary.slice(colon + 1).trim()];
    }
    return [summary, ""];
  }
  return [tool.label, ""];
}

function ToolRow({ tool }: { tool: ToolEvent }) {
  const [name, meta] = toolRowParts(tool);
  return (
    <div className="tool-row">
      <div className="tool-ico">
        {tool.running ? (
          <div className="tool-spinner" />
        ) : (
          <svg
            className="anim-pop"
            width="20"
            height="20"
            viewBox="0 0 20 20"
            fill="none"
            stroke="#8FBBA6"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="10" cy="10" r="8" />
            <path d="M6.5 10.2l2.4 2.4 4.6-4.8" />
          </svg>
        )}
      </div>
      <span className="tool-name">{name}</span>
      {meta && <span className="tool-meta">{meta}</span>}
    </div>
  );
}

function AssistantBlock({
  content,
  showActions,
  onRegenerate,
  onScheduleDaily,
}: {
  content: string;
  showActions: boolean;
  onRegenerate: () => void;
  onScheduleDaily: () => void;
}) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div style={{ marginTop: 22 }}>
      <AnswerContent content={content} />
      {showActions && (
        <div className="actions-row" style={{ marginTop: 16 }}>
          <button type="button" className="icon-btn muted" aria-label="Copy" onClick={copy}>
            {copied ? <CheckIcon size={18} /> : <CopyIcon size={18} />}
          </button>
          <button
            type="button"
            className="icon-btn muted"
            aria-label="Regenerate"
            onClick={onRegenerate}
          >
            <RefreshIcon size={18} />
          </button>
          <button type="button" className="action-primary" onClick={onScheduleDaily}>
            <CalendarIcon size={16} />
            Schedule this daily
          </button>
        </div>
      )}
    </div>
  );
}

export function Conversation({
  messages,
  isStreaming,
  statusText,
  activeTools,
  streamingText,
  onSend,
  onStop,
  onNewChat,
  onOpenMenu,
  onRegenerate,
  onScheduleDaily,
}: ConversationProps) {
  const [input, setInput] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, activeTools, statusText, streamingText]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || isStreaming) return;
    setInput("");
    onSend(trimmed);
  };

  const lastAssistantId = [...messages]
    .reverse()
    .find((message) => message.role === "assistant")?.id;

  const label = statusText || "Thinking";

  return (
    <div className="screen">
      <div style={{ display: "flex", alignItems: "center", gap: 12, padding: "24px 16px 12px 16px" }}>
        <button type="button" className="icon-btn" onClick={onOpenMenu} aria-label="Open menu">
          <MenuIcon size={20} />
        </button>
        <h1 style={{ margin: 0, flex: 1, fontSize: 24, fontWeight: 800, letterSpacing: "-0.04em" }}>
          Summarizer
        </h1>
        <button type="button" className="icon-btn solid" onClick={onNewChat} aria-label="New chat">
          <PlusIcon size={20} />
        </button>
      </div>

      <div className="scroll-area no-scrollbar" style={{ padding: "8px 20px 24px 20px" }}>
        {messages.map((message, index) => {
          if (message.role === "user") {
            return (
              <div
                key={message.id}
                className="anim-rise"
                style={{
                  display: "flex",
                  justifyContent: "flex-end",
                  marginTop: index === 0 ? 0 : 18,
                }}
              >
                <div
                  style={{
                    padding: "12px 18px",
                    borderRadius: "22px 22px 6px 22px",
                    background: "var(--pri)",
                    color: "var(--pril)",
                    fontSize: 16,
                    fontWeight: 600,
                    letterSpacing: "-0.01em",
                    maxWidth: "86%",
                    wordBreak: "break-word",
                  }}
                >
                  {message.content}
                </div>
              </div>
            );
          }

          const isLastAssistant = message.id === lastAssistantId;
          return (
            <div key={message.id}>
              <AssistantBlock
                content={message.content}
                showActions={isLastAssistant && !isStreaming}
                onRegenerate={onRegenerate}
                onScheduleDaily={onScheduleDaily}
              />
            </div>
          );
        })}

        {isStreaming && (
          <>
            <div className="streaming-row">
              <Orb />
              <div className="stream-label">
                {label}
                <span className="stream-dots">
                  <span className="stream-dot" />
                  <span className="stream-dot" style={{ animationDelay: "0.15s" }} />
                  <span className="stream-dot" style={{ animationDelay: "0.3s" }} />
                </span>
              </div>
            </div>

            {activeTools.length > 0 && (
              <div className="tool-card">
                {activeTools.map((tool, index) => (
                  <ToolRow key={`${tool.name}-${index}`} tool={tool} />
                ))}
                <div className="progress">
                  <div />
                </div>
              </div>
            )}

            {streamingText && (
              <div style={{ marginTop: 22 }}>
                <AnswerContent content={streamingText} animate={false} />
              </div>
            )}
          </>
        )}

        <div ref={endRef} />
      </div>

      <form
        onSubmit={submit}
        style={{
          display: "flex",
          alignItems: "center",
          gap: 8,
          margin: "8px 16px calc(24px + env(safe-area-inset-bottom, 0px)) 16px",
        }}
      >
        <label htmlFor="chat-ask" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>
          Ask
        </label>
        <input
          id="chat-ask"
          type="text"
          className="input-pill"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={isStreaming ? "Generating…" : "Ask a follow-up…"}
        />
        {isStreaming ? (
          <button
            type="button"
            className="send-btn stop-btn"
            aria-label="Stop generating"
            onClick={onStop}
          >
            <StopIcon size={20} />
          </button>
        ) : (
          <button
            type="submit"
            className="send-btn"
            aria-label="Send"
            disabled={!input.trim()}
          >
            <SendIcon size={22} />
          </button>
        )}
      </form>
    </div>
  );
}
