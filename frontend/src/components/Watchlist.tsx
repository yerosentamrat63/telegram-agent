import { useEffect, useState, type FormEvent } from "react";
import {
  addWatchlistItem,
  fetchChats,
  fetchWatchlist,
  removeWatchlistItem,
  TelegramDialog,
  WatchlistItem,
} from "../lib/api";
import { MenuIcon } from "./Icons";

interface WatchlistProps {
  onOpenMenu: () => void;
}

export function Watchlist({ onOpenMenu }: WatchlistProps) {
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [dialogs, setDialogs] = useState<TelegramDialog[]>([]);
  const [query, setQuery] = useState("");
  const [loadingChats, setLoadingChats] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchWatchlist()
      .then(setWatchlist)
      .catch((err: Error) => setError(err.message || "Could not load watchlist."));
    fetchChats("")
      .then(setDialogs)
      .catch((err: Error) => setError(err.message || "Could not load chats."))
      .finally(() => setLoadingChats(false));
  }, []);

  const search = async (e: FormEvent) => {
    e.preventDefault();
    setLoadingChats(true);
    setError(null);
    try {
      setDialogs(await fetchChats(query.trim()));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load chats.");
    } finally {
      setLoadingChats(false);
    }
  };

  const toggle = async (dialog: TelegramDialog) => {
    try {
      if (watchlist.some((item) => item.chat_id === dialog.id)) {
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
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update watchlist.");
    }
  };

  const pinnedIds = new Set(watchlist.map((item) => item.chat_id));
  const pinnedDialogs: TelegramDialog[] = watchlist.map((item) => ({
    id: item.chat_id,
    name: item.chat_title,
    chat_type: (item.chat_type as TelegramDialog["chat_type"]) || "channel",
    unread: 0,
    username: null,
  }));
  const items = [...pinnedDialogs, ...dialogs.filter((dialog) => !pinnedIds.has(dialog.id))];

  return (
    <div className="screen">
      <div style={{ padding: "20px 20px 0 20px" }}>
        <button type="button" className="icon-btn" onClick={onOpenMenu} aria-label="Open menu">
          <MenuIcon size={20} />
        </button>
      </div>

      <div style={{ padding: "14px 20px 0 20px", display: "flex", flexDirection: "column", gap: 8 }}>
        <span className="eyebrow eyebrow-wide">Pinned chats</span>
        <h1
          style={{
            margin: 0,
            fontSize: 38,
            fontWeight: 800,
            letterSpacing: "-0.045em",
            lineHeight: 1,
          }}
        >
          Watchlist
        </h1>
      </div>

      <div className="scroll-area no-scrollbar" style={{ padding: "14px 20px 24px 20px" }}>
        <p style={{ margin: "0 0 12px 0", fontSize: 13, lineHeight: 1.5, color: "var(--mut)" }}>
          Pinned chats are checked automatically when you ask “What did I miss?”.
        </p>

        <form onSubmit={search} style={{ display: "flex", gap: 8, marginBottom: 14 }}>
          <input
            type="text"
            className="input-pill"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search channels, groups, DMs…"
            aria-label="Search chats"
          />
          <button type="submit" className="btn-primary" style={{ padding: "0 20px" }}>
            Find
          </button>
        </form>

        {error && (
          <p style={{ margin: "0 0 10px 0", fontSize: 13, lineHeight: 1.4, color: "var(--bad)" }}>
            {error}
          </p>
        )}

        <div className="eyebrow" style={{ padding: 0, marginBottom: 10 }}>
          {watchlist.length} pinned
        </div>

        {loadingChats ? (
          <div style={{ padding: "28px 0", textAlign: "center" }}>
            <span className="eyebrow">Loading chats…</span>
          </div>
        ) : items.length === 0 ? (
          <p style={{ margin: "28px 0 0 0", textAlign: "center", fontSize: 14, color: "var(--mut)" }}>
            No chats found.
          </p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {items.map((dialog) => {
              const pinned = pinnedIds.has(dialog.id);
              return (
                <div key={dialog.id} className="wl-row">
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div
                      style={{
                        fontSize: 15,
                        fontWeight: 600,
                        letterSpacing: "-0.01em",
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                    >
                      {dialog.name}
                    </div>
                    <div
                      className="mono"
                      style={{
                        marginTop: 4,
                        fontSize: 10,
                        letterSpacing: "0.08em",
                        textTransform: "uppercase",
                        color: "var(--mut)",
                      }}
                    >
                      {dialog.chat_type}
                      {dialog.unread > 0 ? ` · ${dialog.unread} unread` : ""}
                    </div>
                  </div>
                  <button
                    type="button"
                    className={`pin-btn${pinned ? " on" : ""}`}
                    onClick={() => toggle(dialog)}
                  >
                    {pinned ? "Pinned" : "Pin"}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
