import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': '/src' },
  },
  server: {
    port: 5174,
    proxy: {
      // 带尾斜杠的前缀匹配,避免误伤 /apikeys 等前端路由
      '/api/': {
        target: 'http://127.0.0.1:9223',
        changeOrigin: true,
      },
    },
  },
  build: {
    target: 'es2020',
  },
})
