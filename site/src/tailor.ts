import type { Job } from "./jobs"

export type Match = { present: string[]; missing: string[]; highlights: string[] }

// Keep word boundaries and ordinary-language exclusions in sync with indiaok/skills.py.
const ambiguous = new Set(["react", "rest", "excel", "workday"])

function mentions(line: string, skill: string): boolean {
  const escaped = skill.replace(/[{}.*+?^$()|[\]\\]/g, "\\$&")
    .replace(/\s+/g, "\\s*").replace(/[iI]/g, "[iİı]")
  const pattern = new RegExp("(?<![\\p{L}\\p{N}_])" + escaped + "(?![\\p{L}\\p{N}_])", "giu")
  const key = skill.toLowerCase()
  for (const hit of line.matchAll(pattern)) {
    const word = hit[0]
    if (key === "go" && (word !== "Go" || /^[-‑ ]to[-‑ ]/i.test(line.slice(hit.index + word.length)))) continue
    if (ambiguous.has(key) && word === word.toLowerCase()) continue
    return true
  }
  return false
}

function matchingSkills(resume: string, skills: string[]) {
  return new Set(skills.filter((skill) => mentions(resume, skill)))
}

export type SkillMatch = { shared: string[]; other: string[]; score: number }

export function matchJobs(resume: string, jobs: Job[]) {
  // Use one vocabulary across all filters and pages. Scan the file once per distinct tag.
  const skills = matchingSkills(resume, [...new Set(jobs.flatMap(job => job.skills))])
  const matches = new Map<string, SkillMatch>()
  // Without résumé evidence there is no comparison, even for a fully tagged job.
  if (!skills.size) return { skills, matches }
  for (const job of jobs) {
    const listed = [...new Set(job.skills)]
    const shared = listed.filter(skill => skills.has(skill))
    const other = listed.filter(skill => !skills.has(skill))
    // Sørensen–Dice similarity balances coverage of the listing and of the résumé.
    // No tags means unknown, ranked below a measured zero.
    const score = listed.length ? 2 * shared.length / (skills.size + listed.length) : -1
    matches.set(job.id, { shared, other, score })
  }
  return { skills, matches }
}

export function bestMatchesFirst(filtered: Job[], matches: Map<string, SkillMatch>) {
  if (!matches.size) return filtered
  // A stable sort preserves the existing order (including hiring history) for ties.
  return filtered.sort((a, b) => {
    const left = matches.get(a.id)!
    const right = matches.get(b.id)!
    return right.score - left.score || right.shared.length - left.shared.length
  })
}

// Reuse verbatim evidence. Do not invent a qualification, duration or outcome.
export function matchResume(resume: string, skills: string[]): Match {
  const present = [...matchingSkills(resume, skills)]
  const missing = skills.filter((skill) => !present.includes(skill))
  const lines = [
    ...new Set(
      resume
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean),
    ),
  ]
  const hits = lines
    .map((line) => ({
      line,
      score: present.filter((skill) => mentions(line, skill)).length,
    }))
    .filter(({ line, score }) => score && line.length >= 32 && !line.includes("@"))
  hits.sort((a, b) => b.score - a.score)
  return { present, missing, highlights: hits.slice(0, 3).map((hit) => hit.line) }
}

export function draftResume(text: string, title: string, match: Match): string {
  const [first, ...rest] = text.trim().split(/\r?\n/)
  const header = [first]
  while (rest.length && /@|linkedin\.com|github\.com|^\+?\d[\d ()-]{7}/i.test(rest[0])) {
    header.push(rest.shift()!)
  }
  const sections = [header.join("\n"), "Target role — " + title]
  // A mention can be negated. Use keywords for ordering only, never to write a claim.
  // Reorder only contiguous bullets under the same heading. Keep employer history intact.
  const weight = (s: string) => match.present.filter((skill) => mentions(s, skill)).length
  const bullet = (s: string) => /^\s*[•*-]\s+/.test(s)
  for (let i = 0; i < rest.length;) {
    if (!bullet(rest[i])) {
      i++
      continue
    }
    let end = i + 1
    while (end < rest.length && bullet(rest[end])) end++
    rest.splice(i, end - i, ...rest.slice(i, end).sort((a, b) => weight(b) - weight(a)))
    i = end
  }
  if (rest.length) sections.push(rest.join("\n").trim())
  return sections.join("\n\n")
}
