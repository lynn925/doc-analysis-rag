import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'node:path';
// 前端开发服务器 + API 代理
export default defineConfig({
    plugins: [react()],
    resolve: {
        alias: {
            '@': path.resolve(__dirname, './src'),
        },
    },
    server: {
        host: true,
        port: 5173,
        proxy: {
            '/api': {
                target: 'http://localhost:8000',
                changeOrigin: true,
            },
        },
    },
});
