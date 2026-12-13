export type Match = { present: string[]; missing: string[]; highlights: string[] }

function mentions(line: string, skill: string): boolean {
  const escaped = skill.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replaceAll(" ", "\\s*")
  return new RegExp("(^|[^a-z0-9])" + escaped + "(?![a-z0-9])", "i").test(line)
}

// Reuse verbatim evidence. Do not invent a qualification, duration or outcome.
export function matchResume(resume: string, skills: string[]): Match {
  const present = skills.filter((skill) => mentions(resume, skill))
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
  if (match.present.length) sections.push("Relevant skills\n" + match.present.join(" · "))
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
