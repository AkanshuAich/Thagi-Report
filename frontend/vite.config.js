import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Development: the React app forwards /api to the FastAPI backend.
// Choose ports without editing this file:  API_URL=http://localhost:8010  and  npx vite --port 5180
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": process.env.API_URL || "http://localhost:3001" } },
});
