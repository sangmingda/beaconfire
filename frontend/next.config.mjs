/** @type {import('next').NextConfig} */
const apiBase = process.env.NEXT_PUBLIC_API_BASE ?? 'http://127.0.0.1:8000/api/v1';
// 浏览器始终请求同源 /api/v1/*，由 rewrites 代理到后端；SSR 直接用绝对基址。
const backendOrigin = apiBase.replace(/\/api\/v1\/?$/, '');

const sandboxed = process.env.NEXT_WORKER_THREADS === '1';

const nextConfig = {
  reactStrictMode: true,
  output: 'standalone',
  experimental: {
    // 受限环境（禁止子进程管道）下设 NEXT_WORKER_THREADS=1：
    // 关闭 webpack 构建子进程、改用 worker_threads 跑构建 worker。
    workerThreads: sandboxed,
    webpackBuildWorker: sandboxed ? false : undefined,
  },
  async rewrites() {
    return [
      {
        source: '/api/v1/:path*',
        destination: `${backendOrigin}/api/v1/:path*`,
      },
    ];
  },
};

export default nextConfig;
