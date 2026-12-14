import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // The backend's CORS setting only allows http://localhost:5173,
    // so fail loudly instead of silently moving to another port.
    port: 5173,
    strictPort: true,
    // Demo on the office network (`npm run dev:demo`): other computers open http://<this PC's IP>:5173.
    // In that mode VITE_API_URL is empty (.env.demo), so the page calls /api on the dev server and
    // Vite forwards it to the backend on this PC. The backend stays on localhost and needs no CORS change.
    // In normal `npm run dev` the app calls VITE_API_URL directly and this proxy is not used.
    proxy: {
      '/api': process.env.API_PROXY_TARGET ?? 'http://localhost:8000',
    },
  },
})
