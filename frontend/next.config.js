/** @type {import('next').NextConfig} */

// /api/* is proxied to the backend by app/api/[...path]/route.ts (a Route
// Handler with a long timeout), not by a rewrite — rewrites time out ~30s,
// which is too short for a cold model load or a long search.
const nextConfig = {
  reactStrictMode: true,
};

module.exports = nextConfig;
