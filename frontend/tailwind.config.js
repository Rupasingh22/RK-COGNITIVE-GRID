/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        obsidian: {
          950: "#050811",
          900: "#080D1A",
          850: "#0C1324",
          800: "#111A30",
          700: "#1A2540",
        },
        gridline: "rgba(148, 163, 184, 0.12)",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "Cascadia Code", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      boxShadow: {
        panel: "0 10px 30px -12px rgba(2, 6, 23, 0.65)",
      },
    },
  },
  plugins: [],
}
