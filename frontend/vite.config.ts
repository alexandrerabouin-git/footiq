import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // API_URL permet de viser un autre backend (ex. une copie de test)
      '/api': process.env.API_URL ?? 'http://localhost:8000',
    },
  },
})
