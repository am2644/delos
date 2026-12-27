import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const env =
  (globalThis as { process?: { env?: Record<string, string | undefined> } }).process?.env || {}

const base = env.VITE_BASE_PATH || '/'
const apiProxyTarget = env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8001'

export default defineConfig({
  base,
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      // Keep dev API calls same-origin so the admin session cookie works on
      // both localhost and 127.0.0.1.
      '/api': { target: apiProxyTarget },
    },
  },
})
