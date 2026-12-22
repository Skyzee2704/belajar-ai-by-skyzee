import path from 'node:path';
import { menuPaths } from './app/lib/routes.mjs';
import { fileURLToPath } from 'node:url';
const root = path.dirname(fileURLToPath(import.meta.url));
/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  devIndicators: false,
  turbopack: { root },
  async rewrites() {
    const catalog = Object.values(menuPaths).filter(path => path !== '/')
      .map(path => ({ source: path + '/:rest*', destination: '/' }));
    const port = process.env.LOCAL_BOT_PORT;
    if (process.env.NODE_ENV !== 'development' || !port || !/^\d+$/.test(port)) return catalog;
    const local = 'http://127.0.0.1:' + port;
    return [
      ...catalog,
      { source: '/local-bot', destination: local + '/screen' },
      ...['/admin', '/admin/:section', '/api/public/stats', '/api/stats', '/api/popular', '/api/prompt-click', '/r/:name', '/m/:name', '/t/:name']
        .map(source => ({ source, destination: local + source })),
    ];
  },
};
export default nextConfig;
