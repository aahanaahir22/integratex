import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  const api = loadEnv(mode, '.', 'INTEGRATEX_').INTEGRATEX_DEV_API ?? 'http://localhost:8000'
  return {
    // Relative assets keep the same build deployable at /, in Docker, and at
    // https://aahanaahir22.github.io/integratex/.
    base: './',
    plugins: [react()],
    build: {
      rollupOptions: {
        output: {
          manualChunks: {
            react: ['react', 'react-dom'],
            motion: ['framer-motion'],
            icons: ['lucide-react'],
          },
        },
      },
    },
    server: {
      port: 5173,
      proxy: {
        '/api': api,
        '/health': api,
      },
    },
  }
})
