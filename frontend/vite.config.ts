import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    // Bind all interfaces so the Windows host can reach the dev server via the
    // WSL2 IP (e.g. http://<wsl-ip>:3000). WSL2's localhost->Windows bridge is
    // flaky and can start refusing connections; 0.0.0.0 routes around it.
    host: true,
    port: 3000,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 3000,
    strictPort: true,
  },
})
