import { filterJobs, posted, type Job } from "./jobs"

const xml = (text: string) => text.replace(/[^\u0009\u000A\u000D\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/gu, "")
  .replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;")

const restricted = (name = "") =>
  ["himalayas", "remotive", "jobiba", "jobiba.com", "remotefirstjobs", "remote first jobs"]
    .includes(name.trim().toLowerCase())

export function rss(jobs: Job[], now: number) {
  // Only syndicate employer listings and partners that permit linked RSS items.
  const items = filterJobs(jobs, new URLSearchParams(), {}, now)
    .filter(j => !restricted(j.source) && !restricted(j.via) &&
      (!j.via || ["jobicy", "remoteok"].includes(j.source)))
    .slice(0,50)
    .map(j => {
      const name = j.title + " at " + j.company + (j.via ? " via " + j.via : "")
      return '<item><title>' + xml(name) + '</title><link>' + xml(j.apply_url) +
        '</link><guid isPermaLink="false">' + xml(j.id) + '</guid><pubDate>' +
        new Date(posted(j)).toUTCString() + '</pubDate></item>'
    })
  return '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>' +
    '<title>IndiaOK</title><link>https://indiaok.kishanr7.com/</link>' +
    '<description>Remote jobs open to applicants in India</description>' +
    items.join("\n") + '</channel></rss>\n'
}
