import React, { useEffect, useState } from "react";
import {
  addWatchlistItem,
  createSchedule,
  deleteSchedule,
  deleteThread,
  fetchChats,
  fetchSchedules,
  fetchWatchlist,
  removeWatchlistItem,
  runScheduleNow,
  ScheduleItem,
  TelegramDialog,
  ThreadSummary,
  updateSchedule,
  WatchlistItem,
} from "../lib/api";
import { getBrowserTimezone } from "../lib/telegram";

export type DrawerTab = "history" | "schedules" | "watchlist";

interface DrawerProps {
  open: boolean;
  initialTab?: DrawerTab;
  threads: ThreadSummary[];
  activeThreadId: string | null;
  onClose: () => void;
  onSelectThread: (threadId: string) => void;
  onNewThread: () => void;
  onThreadsChanged: () => void;
}

export function Drawer({
  open,
  initialTab = "history",
  threads,
  activeThreadId,
  onClose,
  onSelectThread,
  onNewThread,
  onThreadsChanged,
}: DrawerProps) {
  const [tab, setTab] = useState<DrawerTab>(initialTab);
  const [schedules, setSchedules] = useState<ScheduleItem[]>([]);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [dialogs, setDialogs] = useState<TelegramDialog[]>([]);
  const [chatQuery, setChatQuery] = useState("");
  const [loadingChats, setLoadingChats] = useState(false);
  const [runningId, setRunningId] = useState<string | null>(null);

  // New schedule form state
  const [showNewSchedule, setShowNewSchedule] = useState(false);
  const [schedName, setSchedName] = useState("Morning Briefing");
  const [schedTime, setSchedTime] = useState("09:00");
  const [schedDays, setSchedDays] = useState("daily");
  const [schedTz, setSchedTz] = useState(getBrowserTimezone());
  const [schedPrompt, setSchedPrompt] = useState("Summarize what I missed.");

  useEffect(() => {
    setTab(initialTab);
  }, [initialTab]);

  useEffect(() => {
    if (!open) return;
    if (tab === "schedules") {
      fetchSchedules().then(setSchedules).catch(console.error);
    } else if (tab === "watchlist") {
      fetchWatchlist().then(setWatchlist).catch(console.error);
      setLoadingChats(true);
      fetchChats(chatQuery)
        .then(setDialogs)
        .catch(console.error)
        .finally(() => setLoadingChats(false));
    }
  }, [open, tab]);

  if (!open) return null;

  const pinnedIds = new Set(watchlist.map((w) => w.chat_id));

  const handleSearchChats = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoadingChats(true);
    try {
      setDialogs(await fetchChats(chatQuery));
    } finally {
      setLoadingChats(false);
    }
  };

  const handleToggleWatch = async (dialog: TelegramDialog) => {
    if (pinnedIds.has(dialog.id)) {
      setWatchlist(await removeWatchlistItem(dialog.id));
    } else {
      setWatchlist(
        await addWatchlistItem({
          chat_id: dialog.id,
          chat_title: dialog.name,
          chat_type: dialog.chat_type,
        })
      );
    }
  };

  const handleCreateSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    const created = await createSchedule({
      name: schedName,
      time_hhmm: schedTime,
      days_of_week: schedDays,
      timezone: schedTz,
      prompt: schedPrompt,
    });
    setSchedules((prev) => [...prev, created]);
    setShowNewSchedule(false);
  };

  const handleToggleSchedule = async (s: ScheduleItem) => {
    const updated = await updateSchedule(s.id, { enabled: !s.enabled });
    setSchedules((prev) => prev.map((item) => (item.id === s.id ? updated : item)));
  };

  const handleRunNow = async (s: ScheduleItem) => {
    setRunningId(s.id);
    try {
      const res = await runScheduleNow(s.id);
      onThreadsChanged();
      onSelectThread(res.thread_id);
      onClose();
    } finally {
      setRunningId(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex">
      <div className="fixed inset-0 bg-black/60" onClick={onClose} />
      <aside className="relative z-10 flex h-full w-80 max-w-[88vw] flex-col border-r border-white/10 bg-tg-bg shadow-2xl">
        <div className="flex items-center justify-between border-b border-white/10 px-3 py-3">
          <div className="flex gap-1 rounded-xl bg-tg-secondary p-1 text-xs">
            {(["history", "schedules", "watchlist"] as DrawerTab[]).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={`rounded-lg px-2.5 py-1 capitalize transition ${
                  tab === t ? "bg-tg-accent text-tg-accentText" : "text-tg-hint"
                }`}
              >
                {t}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-tg-hint hover:bg-white/5"
            aria-label="Close drawer"
          >
            ✕
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-3">
          {tab === "history" && (
            <div className="space-y-2">
              <button
                type="button"
                onClick={() => {
                  onNewThread();
                  onClose();
                }}
                className="w-full rounded-xl bg-tg-accent px-3 py-2 text-xs font-medium text-tg-accentText"
              >
                + New Chat
              </button>
              {threads.length === 0 ? (
                <p className="pt-6 text-center text-xs text-tg-hint">No saved chats yet.</p>
              ) : (
                threads.map((t) => (
                  <div
                    key={t.id}
                    className={`flex items-center justify-between rounded-xl border px-3 py-2 text-xs ${
                      t.id === activeThreadId
                        ? "border-sky-400/60 bg-tg-secondary"
                        : "border-white/10 bg-tg-secondary/50"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        onSelectThread(t.id);
                        onClose();
                      }}
                      className="flex-1 truncate text-left"
                    >
                      <div className="truncate font-medium text-tg-text">{t.title}</div>
                      <div className="mt-0.5 text-[11px] text-tg-hint">
                        {t.source === "schedule" ? "Scheduled digest • " : ""}
                        {t.message_count} msg(s)
                      </div>
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        await deleteThread(t.id);
                        onThreadsChanged();
                      }}
                      className="ml-2 text-tg-hint hover:text-rose-400"
                      aria-label="Delete thread"
                    >
                      🗑
                    </button>
                  </div>
                ))
              )}
            </div>
          )}

          {tab === "schedules" && (
            <div className="space-y-3">
              <button
                type="button"
                onClick={() => setShowNewSchedule((v) => !v)}
                className="w-full rounded-xl bg-tg-accent px-3 py-2 text-xs font-medium text-tg-accentText"
              >
                {showNewSchedule ? "Cancel" : "+ Add Schedule"}
              </button>

              {showNewSchedule && (
                <form
                  onSubmit={handleCreateSchedule}
                  className="space-y-2 rounded-xl border border-white/10 bg-tg-secondary p-3 text-xs"
                >
                  <input
                    value={schedName}
                    onChange={(e) => setSchedName(e.target.value)}
                    placeholder="Schedule name"
                    required
                    className="w-full rounded-lg border border-white/10 bg-tg-bg px-2.5 py-1.5 text-tg-text"
                  />
                  <div className="flex gap-2">
                    <input
                      type="time"
                      value={schedTime}
                      onChange={(e) => setSchedTime(e.target.value)}
                      required
                      className="flex-1 rounded-lg border border-white/10 bg-tg-bg px-2.5 py-1.5 text-tg-text"
                    />
                    <select
                      value={schedDays}
                      onChange={(e) => setSchedDays(e.target.value)}
                      className="flex-1 rounded-lg border border-white/10 bg-tg-bg px-2 py-1.5 text-tg-text"
                    >
                      <option value="daily">Daily</option>
                      <option value="weekdays">Weekdays</option>
                      <option value="weekends">Weekends</option>
                    </select>
                  </div>
                  <input
                    value={schedTz}
                    onChange={(e) => setSchedTz(e.target.value)}
                    placeholder="Timezone (e.g. Africa/Addis_Ababa)"
                    className="w-full rounded-lg border border-white/10 bg-tg-bg px-2.5 py-1.5 text-tg-text"
                  />
                  <textarea
                    rows={2}
                    value={schedPrompt}
                    onChange={(e) => setSchedPrompt(e.target.value)}
                    placeholder="What should I summarize or extract?"
                    className="w-full rounded-lg border border-white/10 bg-tg-bg px-2.5 py-1.5 text-tg-text"
                  />
                  <button
                    type="submit"
                    className="w-full rounded-lg bg-emerald-600 py-1.5 font-medium text-white"
                  >
                    Save Schedule
                  </button>
                </form>
              )}

              {schedules.length === 0 ? (
                <p className="pt-4 text-center text-xs text-tg-hint">
                  No schedules yet. Add one above or ask in chat!
                </p>
              ) : (
                schedules.map((s) => (
                  <div
                    key={s.id}
                    className="space-y-2 rounded-xl border border-white/10 bg-tg-secondary p-3 text-xs"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-semibold text-tg-text">{s.name}</div>
                        <div className="text-[11px] text-tg-hint">
                          {s.time_hhmm} • {s.days_of_week} • {s.timezone}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleToggleSchedule(s)}
                        className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                          s.enabled ? "bg-emerald-500/20 text-emerald-300" : "bg-white/10 text-tg-hint"
                        }`}
                      >
                        {s.enabled ? "ON" : "OFF"}
                      </button>
                    </div>
                    <p className="line-clamp-2 text-[11px] text-tg-hint">{s.prompt}</p>
                    <div className="flex items-center justify-between pt-1">
                      <button
                        type="button"
                        disabled={runningId === s.id}
                        onClick={() => handleRunNow(s)}
                        className="rounded-lg bg-white/10 px-2.5 py-1 text-[11px] text-tg-text hover:bg-white/15 disabled:opacity-40"
                      >
                        {runningId === s.id ? "Running…" : "▶ Run now"}
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          await deleteSchedule(s.id);
                          setSchedules((prev) => prev.filter((item) => item.id !== s.id));
                        }}
                        className="text-[11px] text-rose-400"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {tab === "watchlist" && (
            <div className="space-y-3">
              <p className="text-[11px] text-tg-hint">
                Pinned chats are checked automatically when you ask “What did I miss?”.
              </p>
              <form onSubmit={handleSearchChats} className="flex gap-1.5">
                <input
                  value={chatQuery}
                  onChange={(e) => setChatQuery(e.target.value)}
                  placeholder="Search channels, groups, DMs…"
                  className="flex-1 rounded-xl border border-white/10 bg-tg-secondary px-2.5 py-1.5 text-xs text-tg-text"
                />
                <button
                  type="submit"
                  className="rounded-xl bg-tg-accent px-3 py-1.5 text-xs text-tg-accentText"
                >
                  Find
                </button>
              </form>

              {loadingChats ? (
                <p className="text-center text-xs text-tg-hint">Loading chats…</p>
              ) : (
                <div className="space-y-1.5">
                  {dialogs.map((d) => {
                    const pinned = pinnedIds.has(d.id);
                    return (
                      <div
                        key={d.id}
                        className="flex items-center justify-between rounded-xl border border-white/10 bg-tg-secondary/60 px-2.5 py-2 text-xs"
                      >
                        <div className="min-w-0 flex-1 pr-2">
                          <div className="truncate font-medium text-tg-text">{d.name}</div>
                          <div className="text-[10px] text-tg-hint">
                            {d.chat_type}
                            {d.unread > 0 ? ` • ${d.unread} unread` : ""}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => handleToggleWatch(d)}
                          className={`rounded-lg px-2.5 py-1 text-[11px] font-medium ${
                            pinned ? "bg-tg-accent text-tg-accentText" : "bg-white/10 text-tg-hint"
                          }`}
                        >
                          {pinned ? "Pinned" : "Pin"}
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
