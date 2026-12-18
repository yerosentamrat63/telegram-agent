function startOfDay(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}

function dayDiff(date: Date): number {
  return Math.round((startOfDay(new Date()) - startOfDay(date)) / 86_400_000);
}

function hoursMinutes(date: Date): string {
  const hh = String(date.getHours()).padStart(2, "0");
  const mm = String(date.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

export function formatHistoryDate(iso?: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diff = dayDiff(date);
  const time = hoursMinutes(date);
  if (diff === 0) return `Today · ${time}`;
  if (diff === 1) return `Yesterday · ${time}`;
  if (diff > 1 && diff < 7) {
    return `${date.toLocaleDateString("en-US", { weekday: "short" })} · ${time}`;
  }
  return `${date.toLocaleDateString("en-US", { day: "numeric", month: "short" })} · ${time}`;
}

export function formatShortDay(iso?: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diff = dayDiff(date);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yest";
  if (diff > 1 && diff < 7) {
    return date.toLocaleDateString("en-US", { weekday: "short" });
  }
  return date.toLocaleDateString("en-US", { day: "numeric", month: "short" });
}

export function formatDaysOfWeek(days: string): string {
  const spec = (days || "daily").trim().toLowerCase();
  if (spec === "daily") return "Daily";
  if (spec === "weekdays") return "Weekdays";
  if (spec === "weekends") return "Weekends";
  return spec
    .split(",")
    .map((part) => part.trim().slice(0, 3))
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(", ");
}
