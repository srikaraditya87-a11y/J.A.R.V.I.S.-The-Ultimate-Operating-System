import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        jarvis: {
          black: "#000000",
          panel: "#050A14",
          cyan: "#00D4FF",
          airlock: "#FF3B5C",
        },
      },
    },
  },
  plugins: [],
};

export default config;
