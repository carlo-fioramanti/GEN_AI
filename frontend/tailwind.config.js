/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        brand: {
          50: "#F6F4FF",
          100: "#EEE8FF",
          200: "#DDD4FE",
          300: "#C0AEFC",
          400: "#9B7DF7",
          500: "#8D73F7",
          600: "#6D4BE8",
          700: "#5938D4",
          800: "#472BB0",
          900: "#281C5C",
        },
        surface: {
          canvas: "#FAFAFE",
          sidebar: "#F6F4FF",
          card: "#FFFFFF",
          border: "#E9E5F8",
        },
      },
      boxShadow: {
        card: "0 2px 12px rgba(45, 30, 110, 0.045)",
        soft: "0 4px 20px rgba(72, 48, 168, 0.07)",
      },
      borderRadius: {
        "2xl": "1rem",
        "3xl": "1.25rem",
      },
    },
  },
  plugins: [],
};
