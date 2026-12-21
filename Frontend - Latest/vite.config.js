import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import os from 'node:os'

const DEV_PORT = 5173

// The address a phone on the same network can open while developing (the dev server listens on the
// network: `host: true`). Used by the Get the app QR code only when the page itself is opened on
// localhost, which a phone cannot reach. VITE_PUBLIC_APP_URL in .env always wins over it.
function lanUrl() {
  const nets = Object.values(os.networkInterfaces()).flat().filter(Boolean)
  const ip = nets.find((n) => n.family === 'IPv4' && !n.internal && /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(n.address))
  return ip ? `http://${ip.address}:${DEV_PORT}` : ''
}

// https://vite.dev/config/
export default defineConfig(({ command }) => ({
  plugins: [react()],
  define: {
    __DEV_LAN_URL__: JSON.stringify(command === 'serve' ? lanUrl() : ''),
  },
  server: {
    port: DEV_PORT,
    host: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: false,
      }
    }
  }
}))
