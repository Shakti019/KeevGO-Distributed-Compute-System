/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Segoe UI Variable Text"', '"Inter"', '"Segoe UI"', "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', '"Cascadia Code"', "Consolas", "monospace"],
      },
      boxShadow: {
        "chrome-card": "0 1px 3px rgba(0,0,0,0.06), 0 6px 18px rgba(0,0,0,0.04)",
        "chrome-card-hover": "0 10px 28px rgba(0,0,0,0.09), 0 2px 8px rgba(0,0,0,0.05)",
        "dark-card": "0 1px 0 rgba(255,255,255,0.04), 0 12px 28px rgba(0,0,0,0.5)",
      },
    },
  },
  plugins: [],
};

