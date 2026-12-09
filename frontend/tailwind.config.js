/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Nunito"', "system-ui", "sans-serif"],
        display: ['"Poppins"', "system-ui", "sans-serif"],
      },
      colors: {
        ink: "#1b2a41",
        paper: "#f2f8ff",
        // Celeste / azul (marca)
        brand: {
          50: "#eef7ff", 100: "#dbeeff", 200: "#bde0ff", 300: "#8ecbff",
          400: "#55acf7", 500: "#2f8cec", 600: "#1f74d6", 700: "#1a5cae", 800: "#164b8a",
        },
        // Acentos vivos y pasteles
        coral: { 50: "#fff0f3", 100: "#ffdde4", 500: "#ff6b8b", 600: "#ec4a6f" },
        sun: { 50: "#fff8e1", 100: "#ffefb8", 500: "#ffbf1f", 600: "#e5a000" },
        mint: { 50: "#e9fbf4", 100: "#c8f4e2", 500: "#2fc99a", 600: "#17a97d" },
        violet: { 50: "#f1eeff", 100: "#e0daff", 500: "#7c6cf0", 600: "#6454d8" },
        ok: "#17a97d",
        warn: "#c98500",
        bad: "#e0435f",
      },
      keyframes: {
        float: { "0%,100%": { transform: "translateY(0)" }, "50%": { transform: "translateY(-12px)" } },
        drift: { "0%": { transform: "translateX(-20px)" }, "100%": { transform: "translateX(40px)" } },
        fadeUp: { "0%": { opacity: 0, transform: "translateY(24px)" }, "100%": { opacity: 1, transform: "translateY(0)" } },
        pop: { "0%": { transform: "scale(.6)", opacity: 0 }, "70%": { transform: "scale(1.08)" }, "100%": { transform: "scale(1)", opacity: 1 } },
        pulseSoft: { "0%,100%": { transform: "scale(1)" }, "50%": { transform: "scale(1.12)" } },
        fillBar: { "0%": { width: "0%" } },
        gradientShift: { "0%": { backgroundPosition: "0% 50%" }, "50%": { backgroundPosition: "100% 50%" }, "100%": { backgroundPosition: "0% 50%" } },
      },
      animation: {
        float: "float 6s ease-in-out infinite",
        "float-slow": "float 9s ease-in-out infinite",
        drift: "drift 18s ease-in-out infinite alternate",
        "fade-up": "fadeUp .7s ease-out both",
        pop: "pop .5s ease-out both",
        "pulse-soft": "pulseSoft 2.4s ease-in-out infinite",
        gradient: "gradientShift 14s ease infinite",
      },
    },
  },
  plugins: [],
};
