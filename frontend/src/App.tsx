import { useCallback, useEffect, useRef, useState } from "react";
import { ChatHome } from "./components/ChatHome";
import { Conversation } from "./components/Conversation";
import { Drawer, NavTab } from "./components/Drawer";
import { History } from "./components/History";
import { NewSchedule } from "./components/NewSchedule";
import type { SchedulePrefill } from "./components/NewSchedule";
import { Schedules } from "./components/Schedules";
import { Watchlist } from "./components/Watchlist";
import {
  ChatMessage,
  deleteThread,
  fetchMe,
  fetchThread,
  fetchThreads,
  streamChat,
  ThreadSummary,
  ToolEvent,
} from "./lib/api";
import { getBrowserTimezone, initMiniApp } from "./lib/telegram";

type Screen = "chat" | "history" | "schedules" | "newSchedule" | "watchlist";

const DEFAULT_PREFILL: SchedulePrefill = {
  name: "Morning Briefing",
  time_hhmm: "09:00",
  days_of_week: "daily",
  prompt: "Summarize what I missed.",
};

const QUICK_SCHEDULE_PREFILL: SchedulePrefill = {
  name: "Daily digest",
  time_hhmm: "09:00",
  days_of_week: "daily",
  prompt: "Summarize what I missed.",
};

function titleFromPrompt(prompt: string): string {
  const clean = prompt.replace(/\s+/g, " ").trim();
  if (!clean) return "Daily digest";
  if (/what did i miss/i.test(clean)) return "Daily digest";
  return clean.length > 40 ? `${clean.slice(0, 38)}…` : clean;
}

export function App() {
  const [screen, setScreen] = useState<Screen>("chat");
  const [drawerOpen, setDrawerOpen] = useState(false);

  const [threads, setThreads] = useState<ThreadSummary[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [authError, setAuthError] = useState<string | null>(null);

  const [isStreaming, setIsStreaming] = useState(false);
  const [statusText, setStatusText] = useState<string | null>(null);
  const [activeTools, setActiveTools] = useState<ToolEvent[]>([]);
  const [streamingText, setStreamingText] = useState("");

  const [prefill, setPrefill] = useState<SchedulePrefill>(DEFAULT_PREFILL);

  const abortRef = useRef<AbortController | null>(null);
  const streamSeqRef = useRef(0);

  const cancelActiveStream = useCallback(() => {
    streamSeqRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
    setIsStreaming(false);
    setStatusText(null);
    setActiveTools([]);
    setStreamingText("");
  }, []);

  const refreshThreads = useCallback(async () => {
    try {
      setThreads(await fetchThreads());
    } catch (err) {
      console.error(err);
    }
  }, []);

  const openThread = useCallback(
    async (threadId: string) => {
      cancelActiveStream();
      try {
        const detail = await fetchThread(threadId);
        setActiveThreadId(detail.id);
        setMessages(detail.messages);
        setScreen("chat");
        setDrawerOpen(false);
      } catch (err) {
        console.error(err);
      }
    },
    [cancelActiveStream]
  );

  useEffect(() => {
    const { initialThreadId } = initMiniApp();
    fetchMe()
      .then((info) => {
        setAuthError(info.connected ? null : "Telegram user client is not connected yet");
        refreshThreads();
        if (initialThreadId) {
          openThread(initialThreadId).catch(console.error);
        }
      })
      .catch((err: Error) => {
        setAuthError(err.message);
      });
  }, [openThread, refreshThreads]);

  const handleNewChat = () => {
    cancelActiveStream();
    setActiveThreadId(null);
    setMessages([]);
    setScreen("chat");
    setDrawerOpen(false);
  };

  const handleStop = () => {
    abortRef.current?.abort();
  };

  const handleSend = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || isStreaming) return;

    setScreen("chat");
    setDrawerOpen(false);

    const userMsg: ChatMessage = { id: `local-${Date.now()}`, role: "user", content: trimmed };
    setMessages((prev) => [...prev, userMsg]);
    setIsStreaming(true);
    setStatusText("Thinking");
    setActiveTools([]);
    setStreamingText("");

    let streamedText = "";
    const streamMsgId = `stream-${Date.now()}`;
    const controller = new AbortController();
    abortRef.current = controller;
    const seq = ++streamSeqRef.current;
    const isCurrent = () => streamSeqRef.current === seq;

    try {
      await streamChat(
        {
          message: trimmed,
          threadId: activeThreadId,
          timezone: getBrowserTimezone(),
          signal: controller.signal,
        },
        {
          onThread: (thread) => {
            if (isCurrent()) setActiveThreadId(thread.id);
          },
          onStatus: (label) => {
            if (isCurrent()) setStatusText(label);
          },
          onToolStart: (tool) => {
            if (!isCurrent()) return;
            setStatusText(tool.label);
            setActiveTools((prev) => [...prev, { ...tool, running: true }]);
          },
          onToolDone: (tool) => {
            if (!isCurrent()) return;
            setActiveTools((prev) => {
              const reverseIndex = [...prev]
                .reverse()
                .findIndex((item) => item.running && item.name === tool.name);
              if (reverseIndex === -1) {
                return [...prev, { ...tool, running: false }];
              }
              const targetIndex = prev.length - 1 - reverseIndex;
              return prev.map((item, index) =>
                index === targetIndex
                  ? { ...item, label: tool.label, summary: tool.summary, running: false }
                  : item
              );
            });
          },
          onToken: (piece) => {
            if (!isCurrent()) return;
            streamedText += piece;
            setStatusText("Writing summary");
            setStreamingText(streamedText);
          },
          onDone: (payload) => {
            if (!isCurrent()) return;
            setMessages((prev) => {
              const finalMsg: ChatMessage = {
                id: streamMsgId,
                role: "assistant",
                content: payload.content,
                tool_events: payload.tool_events,
              };
              const exists = prev.some((message) => message.id === streamMsgId);
              return exists
                ? prev.map((message) => (message.id === streamMsgId ? finalMsg : message))
                : [...prev, finalMsg];
            });
            refreshThreads();
          },
          onError: (message) => {
            if (!isCurrent()) return;
            setMessages((prev) => [
              ...prev,
              { id: `err-${Date.now()}`, role: "assistant", content: `Error: ${message}` },
            ]);
          },
        }
      );
    } catch (err) {
      const errName =
        typeof err === "object" && err !== null && "name" in err
          ? String((err as { name?: string }).name)
          : "";
      if (errName === "AbortError") {
        if (isCurrent() && streamedText.trim()) {
          setMessages((prev) => [
            ...prev,
            {
              id: streamMsgId,
              role: "assistant",
              content: streamedText.trim(),
            },
          ]);
          refreshThreads();
        }
      } else if (isCurrent()) {
        const message = err instanceof Error ? err.message : "Request failed";
        setMessages((prev) => [
          ...prev,
          { id: `err-${Date.now()}`, role: "assistant", content: `Error: ${message}` },
        ]);
      }
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      if (isCurrent()) {
        setIsStreaming(false);
        setStatusText(null);
        setActiveTools([]);
        setStreamingText("");
      }
    }
  };

  const handleClearAll = async () => {
    cancelActiveStream();
    await Promise.all(threads.map((thread) => deleteThread(thread.id).catch(() => undefined)));
    await refreshThreads();
    if (activeThreadId && threads.some((thread) => thread.id === activeThreadId)) {
      setActiveThreadId(null);
      setMessages([]);
    }
  };

  const openNewSchedule = (next?: SchedulePrefill) => {
    setPrefill(next ?? DEFAULT_PREFILL);
    setScreen("newSchedule");
    setDrawerOpen(false);
  };

  const handleScheduleDaily = () => {
    const lastUser = [...messages].reverse().find((message) => message.role === "user");
    const prompt = lastUser?.content.trim() || "Summarize what I missed.";
    setPrefill({
      name: titleFromPrompt(prompt),
      time_hhmm: "09:00",
      days_of_week: "daily",
      prompt,
    });
    setScreen("newSchedule");
  };

  const handleRegenerate = () => {
    const lastUser = [...messages].reverse().find((message) => message.role === "user");
    if (lastUser) {
      handleSend(lastUser.content);
    }
  };

  const handleNavigate = (tab: NavTab) => {
    setScreen(tab);
    setDrawerOpen(false);
  };

  const activeNav: NavTab = screen === "newSchedule" ? "schedules" : screen;
  const showConversation = messages.length > 0 || isStreaming;

  return (
    <div className="app-shell">
      {authError && (
        <div
          style={{
            margin: "12px 16px 0 16px",
            padding: "10px 12px",
            borderRadius: 14,
            border: "1px solid rgba(240, 138, 122, 0.35)",
            background: "rgba(240, 138, 122, 0.1)",
            color: "var(--bad)",
            fontSize: 12,
            lineHeight: 1.4,
          }}
        >
          Backend check failed: {authError}
        </div>
      )}

      {screen === "chat" &&
        (showConversation ? (
          <Conversation
            messages={messages}
            isStreaming={isStreaming}
            statusText={statusText}
            activeTools={activeTools}
            streamingText={streamingText}
            onSend={handleSend}
            onStop={handleStop}
            onNewChat={handleNewChat}
            onOpenMenu={() => setDrawerOpen(true)}
            onRegenerate={handleRegenerate}
            onScheduleDaily={handleScheduleDaily}
          />
        ) : (
          <ChatHome
            onSend={handleSend}
            onOpenNewSchedule={() => openNewSchedule(QUICK_SCHEDULE_PREFILL)}
            onOpenMenu={() => setDrawerOpen(true)}
            isStreaming={isStreaming}
          />
        ))}

      {screen === "history" && (
        <History
          threads={threads}
          onOpenMenu={() => setDrawerOpen(true)}
          onOpenThread={(id) => {
            openThread(id).catch(console.error);
          }}
          onClearAll={handleClearAll}
        />
      )}

      {screen === "schedules" && (
        <Schedules
          onOpenMenu={() => setDrawerOpen(true)}
          onOpenNew={openNewSchedule}
          onOpenThread={(id) => {
            openThread(id).catch(console.error);
          }}
        />
      )}

      {screen === "newSchedule" && (
        <NewSchedule
          initial={prefill}
          onOpenMenu={() => setDrawerOpen(true)}
          onCancel={() => setScreen("schedules")}
          onSaved={() => {
            setScreen("schedules");
            setPrefill(DEFAULT_PREFILL);
          }}
        />
      )}

      {screen === "watchlist" && <Watchlist onOpenMenu={() => setDrawerOpen(true)} />}

      <Drawer
        open={drawerOpen}
        active={activeNav}
        threads={threads}
        onClose={() => setDrawerOpen(false)}
        onNavigate={handleNavigate}
        onNewChat={handleNewChat}
        onSelectThread={(id) => {
          openThread(id).catch(console.error);
        }}
      />
    </div>
  );
}

export default App;
