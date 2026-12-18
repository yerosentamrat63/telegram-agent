import { getTelegramWebApp } from "./telegram";

const API_BASE = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8080")
  .replace(/^\uFEFF/, "")
  .trim()
  .replace(/\/$/, "");

export interface ToolEvent {
  name: string;
  label: string;
  summary?: string;
  running?: boolean;
}

export interface ChatMessage {
  id: string | number;
  role: "user" | "assistant";
  content: string;
  tool_events?: ToolEvent[];
  created_at?: string;
}

export interface ThreadSummary {
  id: string;
  title: string;
  source: "chat" | "schedule";
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ThreadDetail extends ThreadSummary {
  messages: ChatMessage[];
}

export interface TelegramDialog {
  id: number;
  name: string;
  chat_type: "channel" | "group" | "dm";
  unread: number;
  username?: string | null;
}

export interface WatchlistItem {
  chat_id: number;
  chat_title: string;
  chat_type: string;
  added_at?: string;
}

export interface ScheduleItem {
  id: string;
  name: string;
  time_hhmm: string;
  days_of_week: string;
  timezone: string;
  prompt: string;
  chat_ids: number[];
  enabled: boolean;
  last_run_at?: string | null;
}

function authHeaders(): Record<string, string> {
  const initData = getTelegramWebApp()?.initData || "";
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (initData) {
    headers["X-Telegram-Init-Data"] = initData;
  }
  return headers;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { ...authHeaders(), ...(init?.headers || {}) },
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(body || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export async function fetchMe() {
  return apiFetch<{
    user: { id: number; first_name?: string };
    connected: boolean;
    default_timezone: string;
  }>("/api/me");
}

export async function fetchThreads(): Promise<ThreadSummary[]> {
  const data = await apiFetch<{ threads: ThreadSummary[] }>("/api/threads");
  return data.threads;
}

export async function fetchThread(threadId: string): Promise<ThreadDetail> {
  return apiFetch<ThreadDetail>(`/api/threads/${encodeURIComponent(threadId)}`);
}

export async function deleteThread(threadId: string): Promise<void> {
  await apiFetch(`/api/threads/${encodeURIComponent(threadId)}`, { method: "DELETE" });
}

export async function fetchChats(query = ""): Promise<TelegramDialog[]> {
  const qs = query ? `?q=${encodeURIComponent(query)}` : "";
  const data = await apiFetch<{ chats: TelegramDialog[] }>(`/api/chats${qs}`);
  return data.chats;
}

export async function fetchWatchlist(): Promise<WatchlistItem[]> {
  const data = await apiFetch<{ watchlist: WatchlistItem[] }>("/api/watchlist");
  return data.watchlist;
}

export async function addWatchlistItem(item: WatchlistItem): Promise<WatchlistItem[]> {
  const data = await apiFetch<{ watchlist: WatchlistItem[] }>("/api/watchlist", {
    method: "POST",
    body: JSON.stringify(item),
  });
  return data.watchlist;
}

export async function removeWatchlistItem(chatId: number): Promise<WatchlistItem[]> {
  const data = await apiFetch<{ watchlist: WatchlistItem[] }>(`/api/watchlist/${chatId}`, {
    method: "DELETE",
  });
  return data.watchlist;
}

export async function fetchSchedules(): Promise<ScheduleItem[]> {
  const data = await apiFetch<{ schedules: ScheduleItem[] }>("/api/schedules");
  return data.schedules;
}

export async function createSchedule(payload: {
  name: string;
  time_hhmm: string;
  days_of_week: string;
  timezone: string;
  prompt: string;
  chat_ids?: number[];
}): Promise<ScheduleItem> {
  const data = await apiFetch<{ schedule: ScheduleItem }>("/api/schedules", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return data.schedule;
}

export async function updateSchedule(
  id: string,
  payload: Partial<Omit<ScheduleItem, "id">>
): Promise<ScheduleItem> {
  const data = await apiFetch<{ schedule: ScheduleItem }>(`/api/schedules/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
  return data.schedule;
}

export async function deleteSchedule(id: string): Promise<void> {
  await apiFetch(`/api/schedules/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function runScheduleNow(id: string): Promise<{ thread_id: string; content: string }> {
  return apiFetch<{ thread_id: string; content: string }>(
    `/api/schedules/${encodeURIComponent(id)}/run`,
    { method: "POST" }
  );
}

export interface StreamHandlers {
  onThread?: (thread: ThreadSummary) => void;
  onStatus?: (text: string) => void;
  onToolStart?: (tool: ToolEvent) => void;
  onToolDone?: (tool: ToolEvent) => void;
  onToken?: (text: string) => void;
  onDone?: (payload: { thread_id: string; content: string; tool_events: ToolEvent[] }) => void;
  onError?: (message: string) => void;
}

export async function streamChat(
  params: {
    message: string;
    threadId: string | null;
    timezone: string;
    signal?: AbortSignal;
  },
  handlers: StreamHandlers
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/chat`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({
      message: params.message,
      thread_id: params.threadId,
      timezone: params.timezone,
    }),
    signal: params.signal,
  });

  if (!res.ok || !res.body) {
    const errText = await res.text();
    throw new Error(errText || `HTTP ${res.status}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const dispatchBlock = (block: string) => {
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!dataLines.length) return;
    const data = JSON.parse(dataLines.join("\n"));
    if (eventName === "thread") handlers.onThread?.(data.thread);
    else if (eventName === "status") handlers.onStatus?.(data.text);
    else if (eventName === "tool_start") handlers.onToolStart?.(data);
    else if (eventName === "tool_done") handlers.onToolDone?.(data);
    else if (eventName === "token") handlers.onToken?.(data.text);
    else if (eventName === "done") handlers.onDone?.(data);
    else if (eventName === "error") handlers.onError?.(data.message || "Stream error");
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";
    for (const part of parts) {
      if (part.trim()) dispatchBlock(part);
    }
  }
  if (buffer.trim()) {
    dispatchBlock(buffer);
  }
}
