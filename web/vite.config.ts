import react from '@vitejs/plugin-react';
import { configDefaults, defineConfig } from 'vitest/config';

// no node types in this project
declare const process: { env: Record<string, string | undefined> };

export default defineConfig({
  plugins: [react()],
  server: {
    // Host stays as the browser sent it, or our own page would look like another site to the app
    proxy: { '/api': { target: process.env.MF_WEB_PORT ? `http://127.0.0.1:${process.env.MF_WEB_PORT}` : 'http://127.0.0.1:8765', changeOrigin: false } },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
    globals: true,
    // browser/ is Playwright's (npm run test:browser)
    exclude: [...configDefaults.exclude, 'browser/**'],
  },
});
