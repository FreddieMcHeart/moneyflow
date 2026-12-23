// @vitest-environment node
import config from '../vite.config';

// changeOrigin would rewrite Host, and our own page would then look like another site
it('the dev proxy sends /api to the local app and leaves Host alone', () => {
  expect(config.server?.proxy?.['/api']).toMatchObject({
    target: 'http://127.0.0.1:8765',
    changeOrigin: false,
  });
});
