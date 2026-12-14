import { defineConfig } from "vite"
import { resolve } from "node:path"
import { existsSync, readFileSync } from "node:fs"
import { rss } from "./site/src/rss"
import { indiaDate } from "./site/src/jobs"

const securityHeaders = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
  "Content-Security-Policy": [
    "default-src 'none'",
    "script-src 'self' https://static.cloudflareinsights.com",
    "style-src 'self'",
    "font-src 'self'",
    "img-src 'self'",
    "connect-src 'self' https://cloudflareinsights.com",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; "),
}

// Pages combines matching rules. Replace the default policy for fingerprinted assets.
const pagesHeaders = [
  "/*",
  ...Object.entries(securityHeaders).map(([key, value]) => `  ${key}: ${value}`),
  "  Cache-Control: max-age=0, must-revalidate",
  "",
  "/assets/*",
  "  ! Cache-Control",
  "  Cache-Control: public, max-age=31536000, immutable",
  "",
].join("\n")

export default defineConfig({
  root: "site",
  preview: { headers: securityHeaders },
  plugins: [
    {
      name: "copy-public-feed",
      generateBundle() {
        this.emitFile({ type: "asset", fileName: "_headers", source: pagesHeaders })
        for (const fileName of ["data/jobs.json", "data/unclear.json", "data/meta.json", "data/older.json"]) {
          const path = resolve("site", fileName)
          const raw = fileName === "data/older.json" && !existsSync(path) ? "[]" : readFileSync(path, "utf8")
          if (fileName === "data/jobs.json") {
            this.emitFile({ type: "asset", fileName: "feed.xml", source: rss(JSON.parse(raw),Date.now()) })
          }
          // An active past listing gets a new last_seen_at every run. Publish only the
          // month shown on the card, so repeat sightings don't trigger a deployment.
          const source =
            fileName === "data/meta.json"
              ? raw
              : JSON.stringify(JSON.parse(raw), (key, value) =>
                  key === "latest_india_ok" && value ? indiaDate(Date.parse(value)).slice(0, 7) : value,
                )
          this.emitFile({ type: "asset", fileName, source })
        }
      },
    },
  ],
  build: {
    assetsInlineLimit: 0,
    outDir: "../dist",
    emptyOutDir: true,
    rollupOptions: {
      input: {
        index: resolve("site/index.html"),
        about: resolve("site/about/index.html"),
        notFound: resolve("site/404.html"),
      },
    },
  },
})
