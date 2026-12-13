export type HiringHistory = {
  india_ok: number
  region_ok: number
  unclear: number
  excluded: number
  latest_india_ok: string | null
}

export type Job = {
  id: string
  company: string
  hq?: string
  via?: string
  title: string
  eligibility: "india_ok" | "region_ok" | "unclear"
  location?: string
  history?: HiringHistory
  evidence: string
  source: string
  posted_at: string | null
  first_seen_at: string
  deadline: string | null
  employment: string
  skills: string[]
  salary: string
  roles: string[]
  conditions?: string[]
  apply_url: string
}

export type Meta = {
  last_run: string
  jobs_shown: number
  companies_verified: number
  companies_checked: number
  failures: { company: string }[]
}

export type Flag = "saved" | "applied"
export type Flags = Record<string, Partial<Record<Flag, boolean>>>
export const day = 86_400_000
export const posted = (j: Job) => Date.parse(j.posted_at || j.first_seen_at)
export const indiaDate = (time: number) => new Date(time + 330 * 60_000).toISOString().slice(0, 10)

export function historyLine(h?: HiringHistory): string {
  if (!h) return "No history yet"
  const total = h.india_ok + h.region_ok + h.unclear + h.excluded
  if (!total) return "No history yet"
  if (h.india_ok) {
    const latest = h.latest_india_ok
      ? new Date(h.latest_india_ok).toLocaleString("en-US", {
          month: "short",
          year: "numeric",
          timeZone: "Asia/Kolkata",
        })
      : ""
    return `${h.india_ok} past ${h.india_ok === 1 ? "role" : "roles"} open to India${latest ? ", latest " + latest : ""}`
  }
  if (h.region_ok)
    return `${h.region_ok} past ${h.region_ok === 1 ? "role" : "roles"} open across APAC or worldwide`
  return `No confirmed remote India openings in ${total} past ${total === 1 ? "role" : "roles"}`
}

const levels: Record<string, RegExp> = {
  junior: /\b(intern(ship)?|entry[- ]level|junior|jr|graduate|associate|engineer (i|1))\b/i,
  mid: /\b(mid([- ]?level)?|engineer (ii|2))\b/i,
  senior: /\b(senior|sr|engineer (iii|3))\b/i,
  lead: /\b(lead|staff|principal|architect|distinguished)\b/i,
  manager: /\b(manager|head|director|vp)\b/i,
}

export function filterJobs(jobs: Job[], params: URLSearchParams, flags: Flags, now: number): Job[] {
  const view = params.get("view")
  const eligibility = params.get("eligibility")
  const words = (params.get("q") || "").toLowerCase().trim().split(/\s+/)
  const level = params.getAll("level").filter((key) => Object.hasOwn(levels, key))
  const roles = params.getAll("role")
  const age = Number(params.get("days")) || 30
  const result = jobs.filter((j) => {
    const time = posted(j)
    const older = age === 60
    const window = older ? 60 : Math.min(age, 30)
    if (time > now || time < now - window * day ||
      Date.parse(j.first_seen_at) < now - (older ? 60 : 30) * day ||
      (older && (time >= now - 30 * day || j.eligibility === "unclear")))
      return false
    if (params.get("international") === "1" && !international(j)) return false
    if (j.deadline && Date.parse(j.deadline) <= now) return false
    if (view === "saved" || view === "applied") {
      if (!flags[j.id]?.[view]) return false
    }
    if (params.get("job") && j.id !== params.get("job")) return false
    if (eligibility ? eligibility !== j.eligibility : j.eligibility === "unclear") return false
    if (roles.length && !roles.some((role) => j.roles.includes(role))) return false
    if (level.length && !level.some((key) => levels[key].test(j.title))) return false
    const text = [j.company, j.title, j.employment, ...j.skills].join(" ").toLowerCase()
    return words.every((word) => text.includes(word))
  })
  const sort = params.get("sort")
  return result.sort((a, b) => {
    if (eligibility === "unclear") {
      const priority = Number(!!b.history?.india_ok) - Number(!!a.history?.india_ok)
      if (priority) return priority
    }
    if (sort === "company") return a.company.localeCompare(b.company)
    return (posted(b) - posted(a)) * (sort === "oldest" ? -1 : 1)
  })
}

export function international(j: Job): boolean {
  const country = j.hq?.trim()
  return !!country && !/^(india|in|ind|unknown)$/i.test(country)
}

export function clearSuggestion(jobs: Job[], params: URLSearchParams, flags: Flags, now: number) {
  const groups = { q: "your search", role: "the role filter", level: "seniority",
    international: "International employers only", eligibility: "eligibility", days: "the date filter" }
  for (const [key, label] of Object.entries(groups)) {
    if (!params.has(key)) continue
    const next = new URLSearchParams(params)
    next.delete(key)
    if (filterJobs(jobs, next, flags, now).length) return "Try clearing " + label + "."
  }
  return "Try clearing all filters."
}

export const pageSize = 50

export function relative(when: number, now: number): string {
  const minutes = Math.max(0, Math.floor((now - when) / 60000))
  if (minutes < 1) return "just now"
  const [n, unit] =
    minutes < 60
      ? [minutes, "minute"]
      : minutes < 1440
        ? [Math.floor(minutes / 60), "hour"]
        : [Math.floor(minutes / 1440), "day"]
  return n + " " + unit + (n === 1 ? "" : "s") + " ago"
}
