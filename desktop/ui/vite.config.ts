import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath, URL } from 'node:url'

// 桌面应用以 file:// 方式加载构建产物，所以资源路径必须是相对路径。
export default defineConfig({
  base: './',
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    // Electron 用 file:// 加载，chunk 必须是相对路径。
    assetsDir: 'assets',
  },
  server: {
    port: 5183,
    strictPort: true,
  },
})
