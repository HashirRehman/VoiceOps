/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "#0f0f13",
        surface: "#1a1a24",
        border: "#2e2e3e",
        accent: "#6366f1",
        success: "#22c55e",
        error: "#ef4444",
        "text-base": "#e2e2e8",
        "text-muted": "#8888aa",
      },
    },
  },
  plugins: [],
};
