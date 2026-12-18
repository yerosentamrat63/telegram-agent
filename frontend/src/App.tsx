import { useCallback, useEffect, useState } from "react";
import { ChatView } from "./components/ChatView";
import { Drawer, DrawerTab } from "./components/Drawer";
import {
  ChatMessage,
  fetchMe,
  fetchThread,
  fetchThreads,
  streamChat,
  ThreadSummary,
  ToolEvent,
} from "./lib/api";
import { getBrowserTimezone, initMiniApp } from "./lib/telegram";

export function App() {
  const [threads, setThreads] = useState<ThreadSummary[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [activeTitle, setActiveTitle] = useState<string>("Summarizer");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [connected, setConnected] = useState<boolean | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("history");

  const [isStreaming, setIsStreaming] = useState(false);
  const [statusText, setStatusText] = useState<string | null>(null);
  const [activeTools, setActiveTools] = useState<ToolEvent[]>([]);

  const refreshThreads = useCallback(async () => {
    try {
      setThreads(await fetchThreads());
    } catch (err) {
      console.error(err);
    }
  }, []);

  const openThread = useCallback(async (threadId: string) => {
    const detail = await fetchThread(threadId);
    setActiveThreadId(detail.id);
    setActiveTitle(detail.title);
    setMessages(detail.messages);
  }, []);

  useEffect(() => {
    const { initialThreadId } = initMiniApp();
    fetchMe()
      .then((info) => {
        setConnected(info.connected);
        setAuthError(null);
        refreshThreads();
        if (initialThreadId) {
          openThread(initialThreadId).catch(console.error);
        }
      })
      .catch((err: Error) => {
        setConnected(false);
        setAuthError(err.message);
      });
  }, [openThread, refreshThreads]);

  const handleNewThread = () => {
    setActiveThreadId(null);
    setActiveTitle("Summarizer");
    setMessages([]);
  };

  const handleSend = async (text: string) => {
    const userMsg: ChatMessage = { id: `local-${Date.now()}`, role: "user", content: text };
    setMessages((prev) => [...prev, userMsg]);
    setIsStreaming(true);
    setStatusText("Connecting…");
    setActiveTools([]);

    let streamedText = "";
    const streamMsgId = `stream-${Date.now()}`;

    try {
      await streamChat(
        {
          message: text,
          threadId: activeThreadId,
          timezone: getBrowserTimezone(),
        },
        {
          onThread: (thread) => {
            setActiveThreadId(thread.id);
            setActiveTitle(thread.title);
          },
          onStatus: (label) => setStatusText(label),
          onToolStart: (tool) => {
            setStatusText(tool.label);
            setActiveTools((prev) => [...prev, { ...tool, running: true }]);
          },
          onToolDone: (tool) => {
            setActiveTools((prev) =>
              prev.map((t) =>
                t.name === tool.name && t.running ? { ...tool, running: false } : t
              )
            );
          },
          onToken: (piece) => {
            streamedText += piece;
            setStatusText("Writing response…");
            setMessages((prev) => {
              const existing = prev.find((m) => m.id === streamMsgId);
              if (existing) {
                return prev.map((m) =>
                  m.id === streamMsgId ? { ...m, content: streamedText } : m
                );
              }
              return [...prev, { id: streamMsgId, role: "assistant", content: streamedText }];
            });
          },
          onDone: (payload) => {
            setMessages((prev) => {
              const finalMsg: ChatMessage = {
                id: streamMsgId,
                role: "assistant",
                content: payload.content,
                tool_events: payload.tool_events,
              };
              const exists = prev.some((m) => m.id === streamMsgId);
              return exists
                ? prev.map((m) => (m.id === streamMsgId ? finalMsg : m))
                : [...prev, finalMsg];
            });
            refreshThreads();
          },
          onError: (msg) => {
            setMessages((prev) => [
              ...prev,
              { id: `err-${Date.now()}`, role: "assistant", content: `Error: ${msg}` },
            ]);
          },
        }
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Request failed";
      setMessages((prev) => [
        ...prev,
        { id: `err-${Date.now()}`, role: "assistant", content: `Error: ${msg}` },
      ]);
    } finally {
      setIsStreaming(false);
      setStatusText(null);
      setActiveTools([]);
    }
  };

  return (
    <div className="flex h-full flex-col bg-tg-bg text-tg-text">
      <header className="flex items-center justify-between border-b border-white/10 bg-tg-secondary/80 px-3 py-2.5 backdrop-blur">
        <div className="flex min-w-0 items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setDrawerTab("history");
              setDrawerOpen(true);
            }}
            className="rounded-lg p-1.5 text-tg-text hover:bg-white/10"
            aria-label="Open menu"
          >
            ☰
          </button>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold">{activeTitle}</h1>
            <div className="flex items-center gap-1.5 text-[10px] text-tg-hint">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  connected ? "bg-emerald-400" : connected === false ? "bg-rose-400" : "bg-amber-400"
                }`}
              />
              <span>{connected ? "Connected" : connected === false ? "Disconnected" : "Checking…"}</span>
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              setDrawerTab("schedules");
              setDrawerOpen(true);
            }}
            className="rounded-lg bg-white/10 px-2.5 py-1 text-xs text-tg-text"
          >
            Schedules
          </button>
          <button
            type="button"
            onClick={handleNewThread}
            className="rounded-lg bg-tg-accent px-2.5 py-1 text-xs text-tg-accentText"
          >
            + New
          </button>
        </div>
      </header>

      {authError && (
        <div className="border-b border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          Backend check failed: {authError}
        </div>
      )}

      <ChatView
        messages={messages}
        isStreaming={isStreaming}
        statusText={statusText}
        activeTools={activeTools}
        onSend={handleSend}
      />

      <Drawer
        open={drawerOpen}
        initialTab={drawerTab}
        threads={threads}
        activeThreadId={activeThreadId}
        onClose={() => setDrawerOpen(false)}
        onSelectThread={(id) => openThread(id).catch(console.error)}
        onNewThread={handleNewThread}
        onThreadsChanged={refreshThreads}
      />
    </div>
  );
}

export default App;
