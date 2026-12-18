import { useEffect, useState } from "react";
import {
  deleteSchedule,
  fetchSchedules,
  runScheduleNow,
  ScheduleItem,
  updateSchedule,
} from "../lib/api";
import { formatDaysOfWeek, formatHistoryDate } from "../lib/format";
import { CalendarIcon, MenuIcon, PlayIcon, PlusIcon } from "./Icons";
import type { SchedulePrefill } from "./NewSchedule";

interface SchedulesProps {
  onOpenMenu: () => void;
  onOpenNew: (prefill: SchedulePrefill) => void;
  onOpenThread: (threadId: string) => void;
}

const DEFAULT_PREFILL: SchedulePrefill = {
  name: "Morning Briefing",
  time_hhmm: "09:00",
  days_of_week: "daily",
  prompt: "Summarize what I missed.",
};

const SUGGESTED_PREFILL: SchedulePrefill = {
  name: "Morning briefing",
  time_hhmm: "09:00",
  days_of_week: "daily",
  prompt: "Summarize what I missed.",
};

export function Schedules({ onOpenMenu, onOpenNew, onOpenThread }: SchedulesProps) {
  const [schedules, setSchedules] = useState<ScheduleItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [runningId, setRunningId] = useState<string | null>(null);

  useEffect(() => {
    fetchSchedules()
      .then(setSchedules)
      .catch((err: Error) => setError(err.message || "Could not load schedules."))
      .finally(() => setLoading(false));
  }, []);

  const toggle = async (schedule: ScheduleItem) => {
    try {
      const updated = await updateSchedule(schedule.id, { enabled: !schedule.enabled });
      setSchedules((prev) => prev.map((item) => (item.id === schedule.id ? updated : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update schedule.");
    }
  };

  const remove = async (schedule: ScheduleItem) => {
    try {
      await deleteSchedule(schedule.id);
      setSchedules((prev) => prev.filter((item) => item.id !== schedule.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete schedule.");
    }
  };

  const runNow = async (schedule: ScheduleItem) => {
    if (runningId) return;
    setRunningId(schedule.id);
    setError(null);
    try {
      const result = await runScheduleNow(schedule.id);
      onOpenThread(result.thread_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not run schedule.");
    } finally {
      setRunningId(null);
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
          <span className="eyebrow eyebrow-wide">Automatic digests</span>
          <h1
            style={{
              margin: 0,
              fontSize: 38,
              fontWeight: 800,
              letterSpacing: "-0.045em",
              lineHeight: 1,
            }}
          >
            Schedules
          </h1>
        </div>
        <button
          type="button"
          className="icon-btn solid"
          onClick={() => onOpenNew(DEFAULT_PREFILL)}
          aria-label="Add schedule"
        >
          <PlusIcon size={22} />
        </button>
      </div>

      {error && (
        <p
          style={{
            margin: "12px 20px 0 20px",
            fontSize: 13,
            lineHeight: 1.4,
            color: "var(--bad)",
          }}
        >
          {error}
        </p>
      )}

      {loading ? (
        <div style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center" }}>
          <span className="eyebrow">Loading schedules…</span>
        </div>
      ) : schedules.length === 0 ? (
        <>
          <div
            style={{
              flex: 1,
              display: "flex",
              flexDirection: "column",
              justifyContent: "center",
              alignItems: "center",
              gap: 28,
              padding: "0 28px",
            }}
          >
            <div
              style={{
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 14,
                textAlign: "center",
              }}
            >
              <div
                style={{
                  width: 96,
                  height: 96,
                  borderRadius: 48,
                  background: "var(--card)",
                  border: "1px solid var(--line)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  color: "var(--ink)",
                }}
              >
                <CalendarIcon size={44} strokeWidth={1.6} />
              </div>
              <h2
                style={{
                  margin: 0,
                  fontSize: 28,
                  fontWeight: 800,
                  letterSpacing: "-0.04em",
                  lineHeight: 1.05,
                }}
              >
                No schedules yet
              </h2>
              <p style={{ margin: 0, fontSize: 15, lineHeight: 1.45, color: "var(--mut)" }}>
                Add one here, or just ask in chat and it will be set up for you.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onOpenNew(DEFAULT_PREFILL)}
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                gap: 8,
                width: "100%",
                height: 56,
                border: 0,
                borderRadius: 28,
                background: "var(--pri)",
                color: "var(--pril)",
                fontSize: 17,
                fontWeight: 700,
                letterSpacing: "-0.01em",
                cursor: "pointer",
              }}
            >
              Add schedule
            </button>
          </div>

          <div
            style={{
              margin: "0 20px calc(14px + env(safe-area-inset-bottom, 0px)) 20px",
              padding: "14px 16px",
              border: "1px dashed var(--line)",
              borderRadius: 20,
              display: "flex",
              alignItems: "center",
              gap: 12,
            }}
          >
            <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
              <span className="eyebrow" style={{ fontSize: 11, letterSpacing: "0.12em" }}>
                Suggested
              </span>
              <span style={{ fontSize: 16, fontWeight: 700, letterSpacing: "-0.02em" }}>
                Morning briefing · 09:00 daily
              </span>
            </div>
            <button
              type="button"
              onClick={() => onOpenNew(SUGGESTED_PREFILL)}
              style={{
                height: 40,
                padding: "0 16px",
                borderRadius: 20,
                background: "var(--card)",
                border: "1px solid var(--line)",
                color: "var(--ok)",
                display: "flex",
                alignItems: "center",
                fontSize: 14,
                fontWeight: 700,
                cursor: "pointer",
                flex: "none",
              }}
            >
              Use
            </button>
          </div>
        </>
      ) : (
        <div
          className="scroll-area no-scrollbar"
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 12,
            padding: "14px 20px calc(24px + env(safe-area-inset-bottom, 0px)) 20px",
          }}
        >
          {schedules.map((schedule) => (
            <div key={schedule.id} className="sched-card anim-rise">
              <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 10 }}>
                <div style={{ minWidth: 0 }}>
                  <div
                    style={{
                      fontSize: 20,
                      fontWeight: 700,
                      letterSpacing: "-0.03em",
                      lineHeight: 1.15,
                    }}
                  >
                    {schedule.name}
                  </div>
                  <div
                    className="mono"
                    style={{
                      marginTop: 6,
                      fontSize: 11,
                      letterSpacing: "0.06em",
                      color: "var(--mut)",
                    }}
                  >
                    {schedule.time_hhmm} · {formatDaysOfWeek(schedule.days_of_week)} ·{" "}
                    {schedule.timezone}
                  </div>
                </div>
                <button
                  type="button"
                  className={`state-pill ${schedule.enabled ? "on" : "off"}`}
                  onClick={() => toggle(schedule)}
                  aria-label={schedule.enabled ? "Disable schedule" : "Enable schedule"}
                >
                  {schedule.enabled ? "ON" : "OFF"}
                </button>
              </div>

              <p
                style={{
                  margin: 0,
                  fontSize: 14,
                  lineHeight: 1.45,
                  color: "var(--mut)",
                  display: "-webkit-box",
                  WebkitLineClamp: 2,
                  WebkitBoxOrient: "vertical",
                  overflow: "hidden",
                }}
              >
                {schedule.prompt}
              </p>

              {schedule.last_run_at && (
                <span className="mono" style={{ fontSize: 10, letterSpacing: "0.06em", color: "var(--mut)" }}>
                  LAST RUN · {formatHistoryDate(schedule.last_run_at)}
                </span>
              )}

              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, marginTop: 2 }}>
                <button
                  type="button"
                  className="ghost-btn"
                  disabled={runningId === schedule.id}
                  onClick={() => runNow(schedule)}
                >
                  <PlayIcon size={12} />
                  {runningId === schedule.id ? "Running…" : "Run now"}
                </button>
                <button
                  type="button"
                  className="text-btn"
                  style={{ color: "var(--bad)" }}
                  onClick={() => remove(schedule)}
                >
                  Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
