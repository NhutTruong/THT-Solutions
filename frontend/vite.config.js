import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/api': {
        // Phải trùng port backend (start-backend.bat / uvicorn thường dùng 8001)
        target: 'http://127.0.0.1:8001',
        changeOrigin: true,
      }
    }
  }
})
