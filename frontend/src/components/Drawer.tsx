import type { ReactNode } from "react";
import type { ThreadSummary } from "../lib/api";
import { formatShortDay } from "../lib/format";
import {
  CalendarIcon,
  ChatIcon,
  CloseIcon,
  EyeIcon,
  HistoryIcon,
  LockIcon,
  PlusIcon,
} from "./Icons";
import { RingLogo } from "./Logo";

export type NavTab = "chat" | "history" | "schedules" | "watchlist";

interface DrawerProps {
  open: boolean;
  active: NavTab;
  threads: ThreadSummary[];
  onClose: () => void;
  onNavigate: (tab: NavTab) => void;
  onNewChat: () => void;
  onSelectThread: (threadId: string) => void;
}

const NAV_ITEMS: { tab: NavTab; label: string; icon: ReactNode }[] = [
  { tab: "chat", label: "Chat", icon: <ChatIcon size={22} /> },
  { tab: "history", label: "History", icon: <HistoryIcon size={22} /> },
  { tab: "schedules", label: "Schedules", icon: <CalendarIcon size={22} /> },
  { tab: "watchlist", label: "Watchlist", icon: <EyeIcon size={22} /> },
];

export function Drawer({
  open,
  active,
  threads,
  onClose,
  onNavigate,
  onNewChat,
  onSelectThread,
}: DrawerProps) {
  const recent = threads.slice(0, 3);

  return (
    <div className="drawer-root" aria-hidden={!open}>
      <div
        className="drawer-scrim"
        onClick={onClose}
        style={{ opacity: open ? 1 : 0, pointerEvents: open ? "auto" : "none" }}
      />
      <aside
        className="drawer"
        aria-label="Menu"
        style={{
          transform: open ? "translateX(0px)" : "translateX(-110%)",
          pointerEvents: open ? "auto" : "none",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 12, padding: "0 0 14px 6px" }}>
          <RingLogo size={30} hole="#0B1511" />
          <span
            style={{
              flex: 1,
              fontSize: 24,
              fontWeight: 800,
              letterSpacing: "-0.045em",
              color: "#DDEEE3",
            }}
          >
            Summarizer
          </span>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close menu"
            className="icon-btn"
            style={{ borderColor: "#2A4439", color: "#DDEEE3" }}
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <button
          type="button"
          onClick={() => {
            onNewChat();
            onClose();
          }}
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 8,
            height: 52,
            width: "100%",
            border: 0,
            borderRadius: 26,
            background: "#DDEEE3",
            color: "#0F1B16",
            fontSize: 16,
            fontWeight: 800,
            letterSpacing: "-0.01em",
            cursor: "pointer",
          }}
        >
          <PlusIcon size={18} strokeWidth={2.4} />
          New chat
        </button>

        <div className="ml" style={{ marginTop: 22, marginBottom: 4 }}>
          Menu
        </div>
        {NAV_ITEMS.map((item) => (
          <button
            key={item.tab}
            type="button"
            className={`mi${active === item.tab ? " on" : ""}`}
            onClick={() => onNavigate(item.tab)}
          >
            {item.icon}
            {item.label}
          </button>
        ))}

        <div className="ml" style={{ marginTop: 22, marginBottom: 2 }}>
          Recent
        </div>
        {recent.map((thread) => (
          <button
            key={thread.id}
            type="button"
            className="mr"
            onClick={() => onSelectThread(thread.id)}
          >
            <span className="mr-title">{thread.title}</span>
            <span className="ml" style={{ padding: 0, flex: "none" }}>
              {formatShortDay(thread.updated_at)}
            </span>
          </button>
        ))}

        <div style={{ flex: 1 }} />
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 10,
            padding: "0 6px",
            color: "#8FBBA6",
          }}
        >
          <LockIcon size={16} strokeWidth={2} />
          <span className="ml" style={{ padding: 0 }}>
            Read-only on your Telegram
          </span>
        </div>
      </aside>
    </div>
  );
}
