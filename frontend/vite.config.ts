import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  define: {
    // Change à chaque compilation : les données gardées par le navigateur suivent la version.
    'import.meta.env.VITE_BUILD_ID': JSON.stringify(Date.now().toString(36)),
  },
  server: {
    proxy: {
      // API_URL permet de viser un autre backend (ex. une copie de test)
      '/api': process.env.API_URL ?? 'http://localhost:8000',
    },
  },
})
