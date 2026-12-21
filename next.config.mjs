import path from 'node:path';
import { fileURLToPath } from 'node:url';
const root = path.dirname(fileURLToPath(import.meta.url));
/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  devIndicators: false,
  turbopack: { root },
  async rewrites() {
    const port = process.env.LOCAL_BOT_PORT;
    if (process.env.NODE_ENV !== 'development' || !port || !/^\d+$/.test(port)) return [];
    const local = 'http://127.0.0.1:' + port;
    return [
      { source: '/local-bot', destination: local + '/screen' },
      ...['/admin', '/admin/:section', '/api/public/stats', '/api/stats', '/api/popular', '/r/:name', '/m/:name', '/t/:name']
        .map(source => ({ source, destination: local + source })),
    ];
  },
};
export default nextConfig;
