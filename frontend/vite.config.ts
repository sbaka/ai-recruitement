import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
import { devtools } from '@tanstack/devtools-vite'

import { tanstackRouter } from '@tanstack/router-plugin/vite'

import viteReact from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const config = defineConfig(({ mode }) => {
  // The API key lives in backend/.env. The dev server adds it to /api requests,
  // so it never reaches browser code.
  const env = loadEnv(mode, fileURLToPath(new URL('../backend', import.meta.url)), '')
  return {
    resolve: { tsconfigPaths: true },
    server: {
      proxy: {
        '/api': {
          target: process.env.API_URL ?? 'http://127.0.0.1:8000',
          headers: { Authorization: `Bearer ${env.WORDPRESS_API_KEY ?? ''}` },
        },
      },
    },
    plugins: [
      devtools(),
      tailwindcss(),
      tanstackRouter({ target: 'react', autoCodeSplitting: true }),
      viteReact(),
    ],
  }
})

export default config
