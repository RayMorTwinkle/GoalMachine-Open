import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  publicDir: false,
  server: { proxy: { '/v1': 'http://127.0.0.1:8766' } },
  build: { outDir: 'dist-desk', rollupOptions: { input: 'desk.html' } },
});
