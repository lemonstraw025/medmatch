import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Primary brand — a calm, trustworthy medical blue.
        brand: {
          50: "#eef4ff",
          100: "#dbe7ff",
          200: "#bdd2ff",
          300: "#90b3ff",
          400: "#5e8bfb",
          500: "#3a66f0",
          600: "#2449d6",
          700: "#1d39ac",
          800: "#1d3488",
          900: "#1d306d",
        },
        // Secondary accent — a healthy teal, used sparingly.
        accent: {
          50: "#ecfdf7",
          100: "#d0faec",
          200: "#a5f2db",
          300: "#6ee5c4",
          400: "#35cda6",
          500: "#14b28c",
          600: "#089073",
          700: "#0a725e",
          800: "#0c5a4c",
          900: "#0c4a40",
        },
      },
      fontFamily: {
        sans: ["var(--font-inter)", "ui-sans-serif", "system-ui", "sans-serif"],
      },
      spacing: {
        "4.5": "1.125rem",
      },
      boxShadow: {
        card: "0 1px 2px rgba(16, 24, 40, 0.04), 0 4px 16px rgba(16, 24, 40, 0.06)",
        "card-hover": "0 2px 4px rgba(16, 24, 40, 0.06), 0 12px 32px rgba(16, 24, 40, 0.10)",
        soft: "0 1px 3px rgba(16, 24, 40, 0.06)",
      },
      keyframes: {
        "fade-in": {
          from: { opacity: "0" },
          to: { opacity: "1" },
        },
        "fade-up": {
          from: { opacity: "0", transform: "translateY(10px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "slide-in": {
          from: { opacity: "0", transform: "translateX(24px)" },
          to: { opacity: "1", transform: "translateX(0)" },
        },
        "scale-in": {
          from: { opacity: "0", transform: "scale(0.96)" },
          to: { opacity: "1", transform: "scale(1)" },
        },
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
        "pulse-ring": {
          "0%": { transform: "scale(0.8)", opacity: "0.6" },
          "80%, 100%": { transform: "scale(1.6)", opacity: "0" },
        },
      },
      animation: {
        "fade-in": "fade-in 0.4s ease-out",
        "fade-up": "fade-up 0.45s cubic-bezier(0.16, 1, 0.3, 1)",
        "slide-in": "slide-in 0.35s cubic-bezier(0.16, 1, 0.3, 1)",
        "scale-in": "scale-in 0.35s cubic-bezier(0.16, 1, 0.3, 1)",
        "pulse-ring": "pulse-ring 1.8s cubic-bezier(0.2, 0.6, 0.35, 1) infinite",
      },
    },
  },
  plugins: [],
};

export default config;
