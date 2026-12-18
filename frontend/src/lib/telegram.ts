export interface TelegramWebApp {
  initData: string;
  initDataUnsafe?: {
    start_param?: string;
    user?: { id: number; first_name?: string; username?: string };
  };
  colorScheme?: "light" | "dark";
  ready: () => void;
  expand: () => void;
  openTelegramLink?: (url: string) => void;
}

declare global {
  interface Window {
    Telegram?: {
      WebApp?: TelegramWebApp;
    };
  }
}

export function getTelegramWebApp(): TelegramWebApp | undefined {
  return window.Telegram?.WebApp;
}

export function initMiniApp(): { initData: string; initialThreadId: string | null } {
  const tg = getTelegramWebApp();
  if (tg) {
    tg.ready();
    tg.expand();
  }
  const params = new URLSearchParams(window.location.search);
  const threadFromUrl = params.get("thread");
  const startParam = tg?.initDataUnsafe?.start_param || null;
  return {
    initData: tg?.initData || "",
    initialThreadId: threadFromUrl || startParam,
  };
}

export function getBrowserTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}
