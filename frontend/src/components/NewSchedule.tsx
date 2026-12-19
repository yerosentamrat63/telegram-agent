import { useLayoutEffect, useRef, useState, type FormEvent, type UIEvent } from "react";
import { createSchedule } from "../lib/api";
import { getBrowserTimezone } from "../lib/telegram";
import { CalendarIcon, CloseIcon, MenuIcon } from "./Icons";

export interface SchedulePrefill {
  name: string;
  time_hhmm: string;
  days_of_week: string;
  prompt: string;
}

interface NewScheduleProps {
  initial: SchedulePrefill;
  onOpenMenu: () => void;
  onCancel: () => void;
  onSaved: () => void;
}

const WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
type Weekday = (typeof WEEKDAYS)[number];

const HOURS = Array.from({ length: 12 }, (_, i) => i + 1);
const MINUTES = Array.from({ length: 12 }, (_, i) => i * 5);
const ITEM_HEIGHT = 44;

function parseTime(time: string): { hour12: number; minuteIndex: number; pm: boolean } {
  const match = /^(\d{1,2}):(\d{2})$/.exec((time || "").trim());
  const hour24 = match ? Math.max(0, Math.min(23, Number(match[1]))) : 9;
  const minute = match ? Math.max(0, Math.min(59, Number(match[2]))) : 0;
  const hour12 = hour24 % 12 === 0 ? 12 : hour24 % 12;
  return { hour12, minuteIndex: Math.round(minute / 5) % 12, pm: hour24 >= 12 };
}

function todayWeekday(): Weekday {
  const jsDay = new Date().getDay();
  return WEEKDAYS[jsDay === 0 ? 6 : jsDay - 1];
}

function parseRepeat(daysSpec: string): { mode: RepeatMode; days: Weekday[] } {
  const spec = (daysSpec || "daily").trim().toLowerCase();
  if (spec === "daily") return { mode: "daily", days: [] };
  if (spec === "weekdays") return { mode: "weekdays", days: [] };
  if (spec === "weekends") return { mode: "weekly", days: ["sat", "sun"] };
  const parsed = spec
    .split(",")
    .map((part) => part.trim().slice(0, 3))
    .filter((part): part is Weekday => (WEEKDAYS as readonly string[]).includes(part));
  if (parsed.length) return { mode: "weekly", days: parsed };
  return { mode: "daily", days: [] };
}

type RepeatMode = "daily" | "weekdays" | "weekly";

export function NewSchedule({ initial, onOpenMenu, onCancel, onSaved }: NewScheduleProps) {
  const parsedTime = parseTime(initial.time_hhmm);
  const parsedRepeat = parseRepeat(initial.days_of_week);

  const [name, setName] = useState(initial.name);
  const [hour12, setHour12] = useState(parsedTime.hour12);
  const [minuteIndex, setMinuteIndex] = useState(parsedTime.minuteIndex);
  const [pm, setPm] = useState(parsedTime.pm);
  const [repeatMode, setRepeatMode] = useState<RepeatMode>(parsedRepeat.mode);
  const [days, setDays] = useState<Weekday[]>(parsedRepeat.days);
  const [prompt, setPrompt] = useState(initial.prompt);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [timeOpen, setTimeOpen] = useState(false);

  const hoursRef = useRef<HTMLDivElement>(null);
  const minutesRef = useRef<HTMLDivElement>(null);
  const timezone = getBrowserTimezone();

  useLayoutEffect(() => {
    if (!timeOpen) return;
    if (hoursRef.current) hoursRef.current.scrollTop = (hour12 - 1) * ITEM_HEIGHT;
    if (minutesRef.current) minutesRef.current.scrollTop = minuteIndex * ITEM_HEIGHT;
  }, [timeOpen]);

  const hh = String(hour12).padStart(2, "0");
  const mm = String(minuteIndex * 5).padStart(2, "0");
  const time24 = `${String((hour12 % 12) + (pm ? 12 : 0)).padStart(2, "0")}:${mm}`;

  const onHourScroll = (e: UIEvent<HTMLDivElement>) => {
    const index = Math.max(0, Math.min(11, Math.round(e.currentTarget.scrollTop / ITEM_HEIGHT)));
    setHour12(index + 1);
  };

  const onMinuteScroll = (e: UIEvent<HTMLDivElement>) => {
    const index = Math.max(0, Math.min(11, Math.round(e.currentTarget.scrollTop / ITEM_HEIGHT)));
    setMinuteIndex(index);
  };

  const scrollTo = (el: HTMLDivElement | null, index: number) => {
    el?.scrollTo({ top: index * ITEM_HEIGHT, behavior: "smooth" });
  };

  const toggleDay = (day: Weekday) => {
    setDays((prev) => {
      if (prev.includes(day)) {
        if (prev.length === 1) return prev;
        return prev.filter((d) => d !== day);
      }
      return WEEKDAYS.filter((d) => d === day || prev.includes(d));
    });
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (saving) return;
    const cleanName = name.trim();
    const cleanPrompt = prompt.trim();
    if (!cleanName || !cleanPrompt) {
      setError("Add a name and what to send.");
      return;
    }

    let daysSpec = "daily";
    if (repeatMode === "weekdays") {
      daysSpec = "weekdays";
    } else if (repeatMode === "weekly") {
      const chosen = days.length ? days : [todayWeekday()];
      daysSpec = WEEKDAYS.filter((d) => chosen.includes(d)).join(",");
    }

    setSaving(true);
    setError(null);
    try {
      await createSchedule({
        name: cleanName,
        time_hhmm: time24,
        days_of_week: daysSpec,
        timezone,
        prompt: cleanPrompt,
      });
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save schedule.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="screen" onSubmit={handleSubmit}>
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
          <span className="eyebrow eyebrow-wide">Schedules</span>
          <h1
            style={{
              margin: 0,
              fontSize: 38,
              fontWeight: 800,
              letterSpacing: "-0.045em",
              lineHeight: 1,
            }}
          >
            New schedule
          </h1>
        </div>
        <button
          type="button"
          className="icon-btn"
          onClick={onCancel}
          aria-label="Cancel"
        >
          <CloseIcon size={20} />
        </button>
      </div>

      <div className="scroll-area no-scrollbar new-form-scroll">
        <div className="new-form-grid">
          <div className="new-form-col">
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <label htmlFor="schedule-name" className="eyebrow">
                Name
              </label>
              <input
                id="schedule-name"
                type="text"
                className="input-box"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Morning Briefing"
              />
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <span className="eyebrow">Time</span>
              <div className="time-card">
                <div className="time-head">
                  <div className="time-display">
                    {hh}
                    <span style={{ color: "var(--mut)" }}>:</span>
                    {mm}
                    <span className="time-period">{pm ? "PM" : "AM"}</span>
                  </div>
                  <button
                    type="button"
                    className="time-toggle"
                    onClick={() => setTimeOpen((open) => !open)}
                    aria-expanded={timeOpen}
                    aria-controls="schedule-time-picker"
                  >
                    {timeOpen ? "Done" : "Change time"}
                  </button>
                </div>

                {timeOpen && (
                  <div id="schedule-time-picker" className="time-picker">
                    <div className="time-picker-head">
                      <span className="eyebrow">Set time</span>
                      <div className="ampm">
                        <div
                          className="ampm-thumb"
                          style={{ transform: pm ? "translateX(58px)" : "translateX(0px)" }}
                        />
                        <button
                          type="button"
                          className="ampm-btn"
                          onClick={() => setPm(false)}
                          aria-label="AM"
                          style={{ color: pm ? "#DDEEE3" : "#0F1B16" }}
                        >
                          AM
                        </button>
                        <button
                          type="button"
                          className="ampm-btn"
                          onClick={() => setPm(true)}
                          aria-label="PM"
                          style={{ color: pm ? "#0F1B16" : "#DDEEE3" }}
                        >
                          PM
                        </button>
                      </div>
                    </div>

                    <div
                      style={{
                        position: "relative",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        gap: 4,
                        height: 132,
                      }}
                    >
                      <div
                        style={{
                          position: "absolute",
                          left: 0,
                          right: 0,
                          top: 44,
                          height: 44,
                          borderRadius: 14,
                          background: "rgba(221, 238, 227, 0.1)",
                          pointerEvents: "none",
                        }}
                      />
                      <div
                        ref={hoursRef}
                        className="time-wheel"
                        onScroll={onHourScroll}
                        aria-label="Hour"
                      >
                        <div className="time-wheel-spacer" />
                        {HOURS.map((hour, index) => (
                          <div
                            key={hour}
                            className="time-wheel-item"
                            onClick={() => scrollTo(hoursRef.current, index)}
                          >
                            {hour}
                          </div>
                        ))}
                        <div className="time-wheel-spacer" />
                      </div>
                      <div
                        style={{
                          fontSize: 30,
                          fontWeight: 800,
                          color: "var(--mut)",
                          position: "relative",
                          top: -2,
                        }}
                      >
                        :
                      </div>
                      <div
                        ref={minutesRef}
                        className="time-wheel"
                        onScroll={onMinuteScroll}
                        aria-label="Minute"
                      >
                        <div className="time-wheel-spacer" />
                        {MINUTES.map((minute, index) => (
                          <div
                            key={minute}
                            className="time-wheel-item"
                            onClick={() => scrollTo(minutesRef.current, index)}
                          >
                            {String(minute).padStart(2, "0")}
                          </div>
                        ))}
                        <div className="time-wheel-spacer" />
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>

          <div className="new-form-col">
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <span className="eyebrow">Repeat</span>
                <span className="mono" style={{ fontSize: 10, color: "var(--mut)" }}>
                  {timezone}
                </span>
              </div>
              <div className="segment">
                {(
                  [
                    ["daily", "Daily"],
                    ["weekdays", "Weekdays"],
                    ["weekly", "Weekly"],
                  ] as [RepeatMode, string][]
                ).map(([mode, label]) => (
                  <button
                    key={mode}
                    type="button"
                    className={`segment-btn${repeatMode === mode ? " on" : ""}`}
                    onClick={() => setRepeatMode(mode)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              {repeatMode === "weekly" && (
                <div style={{ display: "flex", gap: 6 }}>
                  {WEEKDAYS.map((day) => {
                    const selected = (days.length ? days : [todayWeekday()]).includes(day);
                    return (
                      <button
                        key={day}
                        type="button"
                        className={`day-chip${selected ? " on" : ""}`}
                        onClick={() => toggleDay(day)}
                        aria-label={day}
                        aria-pressed={selected}
                      >
                        {day.slice(0, 2).toUpperCase()}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <label htmlFor="schedule-prompt" className="eyebrow">
                What to send
              </label>
              <input
                id="schedule-prompt"
                type="text"
                className="input-box"
                style={{ fontSize: 16, fontWeight: 500, letterSpacing: "-0.01em" }}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Summarize what I missed."
              />
            </div>

            {error && (
              <p style={{ margin: 0, fontSize: 13, lineHeight: 1.4, color: "var(--bad)" }}>{error}</p>
            )}
          </div>
        </div>
      </div>

      <div
        className="new-form-footer"
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 2,
          padding: "0 20px calc(18px + env(safe-area-inset-bottom, 0px)) 20px",
        }}
      >
        <button
          type="submit"
          disabled={saving}
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 8,
            height: 56,
            width: "100%",
            border: 0,
            borderRadius: 28,
            background: "linear-gradient(90deg, #8FBBA6, #DDEEE3)",
            color: "#0F1B16",
            fontSize: 17,
            fontWeight: 800,
            letterSpacing: "-0.01em",
            cursor: "pointer",
            opacity: saving ? 0.65 : 1,
          }}
        >
          <CalendarIcon size={18} strokeWidth={2.2} />
          {saving ? "Saving…" : "Save schedule"}
        </button>
        <button
          type="button"
          onClick={onCancel}
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            height: 44,
            width: "100%",
            border: 0,
            background: "transparent",
            color: "var(--mut)",
            fontSize: 15,
            fontWeight: 600,
            cursor: "pointer",
          }}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}
