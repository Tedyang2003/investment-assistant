import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'


// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8000',  // apis connecting like /api/stocks auto get routed as localhost:8000/api/stocks
      '/health': 'http://localhost:8000',
    },
  },
})


