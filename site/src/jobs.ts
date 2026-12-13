export type Job = {
  id: string
  company: string
  title: string
  eligibility: "india_ok" | "region_ok"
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
  failures: { company: string }[]
}

export type Flag = "saved" | "applied"
export type Flags = Record<string, Partial<Record<Flag, boolean>>>
export const day = 86_400_000
export const posted = (j: Job) => Date.parse(j.posted_at || j.first_seen_at)
export const indiaDate = (time: number) => new Date(time + 330 * 60_000).toISOString().slice(0, 10)

const levels: Record<string, RegExp> = {
  junior: /\b(intern(ship)?|entry[- ]level|junior|jr|graduate|associate|engineer (i|1))\b/i,
  mid: /\b(mid([- ]?level)?|engineer (ii|2))\b/i,
  senior: /\b(senior|sr|engineer (iii|3))\b/i,
  lead: /\b(lead|staff|principal|architect|distinguished)\b/i,
  manager: /\b(manager|head|director|vp)\b/i,
}

export function filterJobs(jobs: Job[], params: URLSearchParams, flags: Flags, now: number): Job[] {
  const view = params.get("view")
  const words = (params.get("q") || "").toLowerCase().trim().split(/\s+/)
  const level = params.getAll("level").filter((key) => Object.hasOwn(levels, key))
  const roles = params.getAll("role")
  const age = Number(params.get("days")) || 30
  const result = jobs.filter((j) => {
    const time = posted(j)
    if (
      time > now ||
      time < now - Math.min(age, 30) * day ||
      Date.parse(j.first_seen_at) < now - 30 * day
    )
      return false
    if (j.deadline && Date.parse(j.deadline) <= now) return false
    if (view === "saved" || view === "applied") {
      if (!flags[j.id]?.[view]) return false
    }
    if (params.get("job") && j.id !== params.get("job")) return false
    if (params.get("eligibility") && params.get("eligibility") !== j.eligibility) return false
    if (roles.length && !roles.some((role) => j.roles.includes(role))) return false
    if (level.length && !level.some((key) => levels[key].test(j.title))) return false
    const text = [j.company, j.title, j.employment, ...j.skills].join(" ").toLowerCase()
    return words.every((word) => text.includes(word))
  })
  if (params.get("sort") === "company") return result.sort((a, b) => a.company.localeCompare(b.company))
  return result.sort((a, b) => (posted(b) - posted(a)) * (params.get("sort") === "oldest" ? -1 : 1))
}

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
