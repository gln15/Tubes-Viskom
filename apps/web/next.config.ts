import type { NextConfig } from "next";

// No cacheComponents: every page is per-user and dynamic, and its <Activity> would keep a hidden
// workspace (with the patient image) mounted after navigating away.
const nextConfig: NextConfig = {
  output: "standalone", // small Docker image
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
