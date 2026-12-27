
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api/v1/auth': {
        target: 'http://localhost:8001',
        changeOrigin: true,
      },
      '/api/v1/documents': {
        target: 'http://localhost:8001',
        changeOrigin: true,
      },
      '/api/v1/quizzes': {
        target: 'http://localhost:8001',
        changeOrigin: true,
      },
      '/api/v1/jobs': {
        target: 'http://localhost:8002',
        changeOrigin: true,
      },
    },
  },
})
