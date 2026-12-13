import { defineConfig } from "vite"
import { resolve } from "node:path"
import { readFileSync } from "node:fs"

export default defineConfig({
  root: "site",
  publicDir: false,
  plugins: [
    {
      name: "copy-public-feed",
      generateBundle() {
        for (const fileName of ["data/jobs.json", "data/unclear.json", "data/meta.json"]) {
          this.emitFile({ type: "asset", fileName, source: readFileSync(resolve("site", fileName)) })
        }
      },
    },
  ],
  build: {
    outDir: "../dist",
    emptyOutDir: true,
    rollupOptions: {
      input: {
        index: resolve("site/index.html"),
        about: resolve("site/about/index.html"),
      },
    },
  },
})
