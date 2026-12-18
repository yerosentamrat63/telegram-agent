export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        tg: {
          bg: "var(--tg-theme-bg-color, #0f1419)",
          secondary: "var(--tg-theme-secondary-bg-color, #182028)",
          text: "var(--tg-theme-text-color, #f1f5f9)",
          hint: "var(--tg-theme-hint-color, #94a3b8)",
          link: "var(--tg-theme-link-color, #38bdf8)",
          accent: "var(--tg-theme-button-color, #2563eb)",
          accentText: "var(--tg-theme-button-text-color, #ffffff)",
        },
      },
    },
  },
  plugins: [],
};
