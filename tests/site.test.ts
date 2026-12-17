import { test } from "node:test"
import { File } from "node:buffer"
import { readFileSync } from "node:fs"
import assert from "node:assert/strict"
import { clearSuggestion, day, filterJobs, historyLine, indiaDate, pageSize, relative, type Job } from "../site/src/jobs"
import { rss } from "../site/src/rss"
import { fileLimit, readResume, resumeSections } from "../site/src/resume"
import { bestMatchesFirst, draftResume, matchJobs, matchResume } from "../site/src/tailor"

const now = Date.parse("2026-12-13T10:00:00Z")
const age = (n: number) => new Date(now - day * n).toISOString()
const a: Job = {
  id: "a",
  roles: ["engineering", "analyst"],
  company: "Demo",
  title: "Lead Data Engineer",
  eligibility: "india_ok",
  posted_at: age(2),
  first_seen_at: age(1),
  source: "ashby",
  apply_url: "https://example.org",
  evidence: "India",
  employment: "Full-time",
  skills: ["SQL", "Power BI", "Airflow"],
  salary: "",
  deadline: null,
}
const b: Job = {
  ...a,
  id: "b",
  roles: ["science"],
  company: "Beta",
  title: "Senior Data Engineer",
  eligibility: "region_ok",
  posted_at: null,
  first_seen_at: age(0.5),
}
const filter = (params: string) =>
  filterJobs([a, b], new URLSearchParams(params), { a: { saved: true }, b: { applied: true } }, now)

test("international only uses confirmed HQ and keeps ML role filtering", () => {
  const items = [a, { ...b, hq: "India" }, { ...a, id: "c", roles: ["ml"], hq: "Canada" }]
  const p = new URLSearchParams("international=1&role=ml")
  assert.deepEqual(filterJobs(items,p,{},now).map(j => j.id),["c"])
  p.delete("role")
  assert.equal(filterJobs(items,p,{},now).length,1)
  p.set("q","unmatched")
  assert.match(clearSuggestion(items,p,{},now),/search/)
})

test("optional older range is exclusive and expires after day 60", () => {
  const items = [30,31,60,61].map(n => ({ ...a, id: String(n), posted_at: age(n) }))
  items.push({...items[1], id:"unclear", eligibility:"unclear"})
  assert.deepEqual(filterJobs(items,new URLSearchParams(),{},now).map(j=>j.id),["30"])
  assert.deepEqual(filterJobs(items,new URLSearchParams("days=60"),{},now).map(j=>j.id),["31","60"])
  assert.equal(filterJobs(items,new URLSearchParams("days=60&eligibility=unclear"),{},now).length,0)
  assert.equal(pageSize, 50)
})

test("RSS credits permitted sources, escapes text and excludes stale and restricted items", () => {
  const feed = rss([
    { ...a, company:"A&B", title:"<Data Analyst>" },
    { ...b, source:"remoteok", via:"Remote OK", apply_url:"https://remoteok.com/jobs/1" },
    { ...b, source:"jobicy", via:"Jobicy", apply_url:"https://jobicy.com/jobs/1" },
    ...["himalayas", "remotive", "jobiba", "remotefirstjobs", "Himalayas", "Jobiba.com", "Remote First Jobs"]
      .flatMap(name => [
        { ...a, source: name, company: "restricted" },
        { ...a, source: "jobicy", via: name, company: "restricted" },
      ]),
    { ...a, title: "old", posted_at:age(31) },
    { ...a, title: "uncertain", eligibility:"unclear" },
  ],now)
  assert.match(feed,/&lt;Data Analyst&gt; at A&amp;B/)
  assert.match(feed, /<description>Remote jobs open to applicants in India<\/description>/)
  assert.ok(feed.includes("via Remote OK</title><link>https://remoteok.com/jobs/1"))
  assert.ok(feed.includes("via Jobicy</title><link>https://jobicy.com/jobs/1"))
  assert.doesNotMatch(feed,/restricted|uncertain|old at/)
})

const history = {
  india_ok: 1,
  region_ok: 0,
  unclear: 0,
  excluded: 0,
  latest_india_ok: "2026-11-30T20:00:00Z",
}
test("history uses Indian time and never infers a country from exclusions", () => {
  assert.equal(historyLine(), "No history yet")
  assert.equal(historyLine(history), "1 past role open to India, latest Dec 2026")
  const empty = { ...history, india_ok: 0, latest_india_ok: null }
  assert.equal(historyLine(empty), "No history yet")
  assert.match(historyLine({ ...empty, excluded: 3 }), /No confirmed.*3 past roles/)
  assert.match(historyLine({ ...empty, region_ok: 1 }), /APAC/)
})
test("unclear is opt-in, with direct India history first and normal sorting within groups", () => {
  const older: Job = { ...a, id: "c", eligibility: "unclear", company: "Y", history }
  const newer: Job = { ...b, id: "d", eligibility: "unclear", company: "Z", history }
  const region: Job = {
    ...newer,
    id: "e",
    company: "A",
    history: { ...history, india_ok: 0, region_ok: 3, latest_india_ok: null },
  }
  const run = (q: string) => filterJobs([region, a, older, newer], new URLSearchParams(q), {}, now)
  assert.deepEqual(run(""), [a])
  assert.deepEqual(run("eligibility=unclear"), [newer, older, region])
  assert.deepEqual(run("eligibility=unclear&sort=company"), [older, newer, region])
  assert.deepEqual(run("eligibility=unclear&sort=oldest"), [older, newer, region])
  assert.deepEqual(run("eligibility=unclear&job=d"), [newer])
  assert.deepEqual(run("job=d"), [])
})
test("shareable search, eligibility, seniority and age", () => {
  assert.deepEqual(filter("q=Demo+power+bi&level=lead&days=7&eligibility=india_ok"), [a])
  assert.deepEqual(filter("level=senior&days=1"), [b])
  assert.deepEqual(filter("days=1&eligibility=india_ok"), [])
  assert.deepEqual(filter("q=AIRFLOW&sort=oldest"), [a, b])
  assert.deepEqual(filter("job=a"), [a])
})
test("local statuses", () => {
  assert.deepEqual(filter("view=saved"), [a])
  assert.deepEqual(filter("view=applied"), [b])
})
test("role filters support one or more roles without duplicating a mixed job", () => {
  assert.deepEqual(filter("role=analyst"), [a])
  assert.deepEqual(filter("role=science&role=engineering"), [b, a])
  assert.deepEqual(filter("role=engineering&role=analyst&level=lead"), [a])
  assert.deepEqual(filter("role=bi"), [])
  assert.deepEqual(filter("level=senior&level=lead"), [b, a])
})
test("the board keeps the original role links and includes jobs across professions", () => {
  const html = readFileSync(new URL("../site/index.html", import.meta.url), "utf8")
  const roles = [...html.matchAll(/name="role" value="([^"]+)"/g)].map(match => match[1])
  assert.deepEqual(roles.sort(), [
    "analyst", "bi", "design", "education", "engineering", "finance", "healthcare",
    "legal", "marketing", "ml", "operations", "other", "people", "product", "sales",
    "science", "software", "support", "writing",
  ])
  const jobs = roles.map(role => ({ ...a, id: role, roles: [role] }))
  for (const role of roles) {
    const results = filterJobs(jobs, new URLSearchParams({ role }), {}, now)
    assert.deepEqual(results.map(job => job.id), [role])
  }
})
test("stale snapshots and expired postings disappear", () => {
  assert.deepEqual(
    filterJobs(
      [
        { ...a, deadline: age(0) },
        { ...b, first_seen_at: age(31) },
        { ...a, posted_at: age(33) },
      ],
      new URLSearchParams(),
      {},
      now,
    ),
    [],
  )
  assert.equal(relative(now - day * 2, now), "2 days ago")
  assert.equal(indiaDate(Date.parse("2026-12-12T18:30:00Z")), "2026-12-13")
})
test("best match ranks all filtered jobs before pagination, without changing eligibility", () => {
  const recent = Array.from({ length: pageSize }, (_, i) => ({
    ...b, id: String(i), skills: ["SQL"],
  }))
  const jobs: Job[] = [...recent, a, { ...a, id: "stale", posted_at: age(31) },
    { ...a, id: "unclear", eligibility: "unclear" }]
  const { matches } = matchJobs("SQL, PowerBI, AIRFLOW", jobs)
  const filtered = filterJobs(jobs, new URLSearchParams(), {}, now)
  assert.equal(filtered.indexOf(a), pageSize)
  assert.equal(bestMatchesFirst(filtered, matches)[0], a)
  assert.equal(filtered.length, pageSize + 1)
  assert.equal(matches.get(a.id)?.score, 1)
  assert.equal(matches.get("0")?.score, 0.5)
  assert.deepEqual(filterJobs(jobs, new URLSearchParams("role=engineering"), {}, now), [a])
})

test("a broad skill overlap beats a single hit and unknown skills sort last", () => {
  const jobs = [
    { ...b, id: "unknown", skills: [] },
    { ...b, id: "none", skills: ["Java", "SQL"] },
    { ...b, id: "one", skills: ["Python", "Python"] },
    { ...a, skills: ["Python", "NoSQL", "Power BI", "Spark"] },
  ]
  const { skills, matches } = matchJobs("NoSQL, Python, Power BI, JavaScript", jobs)
  assert.deepEqual([...skills].sort(), ["NoSQL", "Power BI", "Python"])
  assert.deepEqual(matches.get("none")?.shared, [])
  assert.deepEqual(matches.get(a.id)?.other, ["Spark"])
  assert.deepEqual(bestMatchesFirst(jobs, matches).map(j => j.id), ["a", "one", "none", "unknown"])
  assert.equal(matches.get("one")?.score, 0.5)
  assert.deepEqual(matches.get("a")?.shared, ["Python", "NoSQL", "Power BI"])
})

test("equal matches retain newest-first order and replacing the résumé recomputes scores", () => {
  const jobs = [a, b, { ...a, id: "c", skills: ["Excel"] }]
  const sorted = filterJobs(jobs, new URLSearchParams(), {}, now)
  const rank = (text: string) => bestMatchesFirst([...sorted], matchJobs(text, jobs).matches).map(j => j.id)
  assert.deepEqual(rank("SQL"), ["b", "a", "c"])
  assert.deepEqual(rank("Excel"), ["c", "b", "a"])
  assert.deepEqual(rank("unrelated"), ["b", "a", "c"])
})

test("no recognised résumé skills means no scores and no change to the chosen order", () => {
  const jobs = [b, a, { ...a, id: "empty", skills: [] }]
  const { skills, matches } = matchJobs("NoSQL instead of JavaScript", jobs)
  assert.equal(skills.size, 0)
  assert.equal(matches.size, 0)
  assert.deepEqual(bestMatchesFirst(jobs, matches).map(job => job.id), ["b", "a", "empty"])
})

test("ranking and the editor ignore ordinary verbs and still find later skill names", () => {
  const skills = ["React", "Workday", "Go", "Excel", "REST"]
  const jobs = [{ ...a, skills }]
  const ordinary = "I react to requests throughout the workday. We go fast and excel at the rest."
  const prose = ordinary + "\nGo-TO-market. Go to market. Go‑to‑market."
  assert.equal(matchJobs(prose, jobs).matches.size, 0)
  assert.deepEqual(matchResume(prose, skills), { present: [], missing: skills, highlights: [] })
  const actual = "I use React, Workday, Go, Excel and REST."
  const mixed = prose + "\n" + actual
  assert.equal(matchJobs(mixed, jobs).matches.get(a.id)?.score, 1)
  assert.deepEqual(matchResume(mixed, skills), { present: skills, missing: [], highlights: [actual] })
})

test("résumé skill matching handles Unicode, punctuation and literal user input", () => {
  const skills = ["Figma", "SQL", "Kafka", "C++", "C#", ".NET", "Power BI"]
  const text = "FİGMA, ſQL, Kafka, C++, C#, .NET, PowerBI"
  assert.deepEqual(matchResume(text, skills).present, skills)
  assert.deepEqual(matchResume("Fıgma", skills).present, ["Figma"])
  assert.deepEqual(matchResume("no_SQL éSQL SQLé {abc}", ["SQL", "{abc}"]).present, ["{abc}"])
})

test("one compound mention counts only for the longest label in ranking and editing", () => {
  const jobs = [{ ...a, skills: ["Looker"] }, { ...b, skills: ["Looker Studio"] }]
  for (const term of ["Looker Studio", "LookerStudio", "LOOKER  STUDIO"]) {
    const { matches } = matchJobs(term, jobs)
    assert.equal(matches.get(a.id)?.score, 0)
    assert.equal(matches.get(b.id)?.score, 1)
    assert.equal(matchJobs(term, [jobs[0]]).matches.size, 0)
    assert.deepEqual(matchResume(term, ["Looker"]).present, [])
    assert.deepEqual(matchResume(term, ["Looker", "Looker Studio"]).present, ["Looker Studio"])
  }
  const terms = ["Looker", "Looker Studio", "Fabric", "Microsoft Fabric"]
  assert.deepEqual(matchResume("Looker, Looker Studio and Microsoft Fabric", terms).present,
    ["Looker", "Looker Studio", "Microsoft Fabric"])
  const text = "Sam\n- Built executive reports in Looker Studio\n- Built executive reports in Looker"
  const match = matchResume(text, ["Looker"])
  assert.deepEqual(match.highlights, ["- Built executive reports in Looker"])
  assert.match(draftResume(text, "Analyst", match), /reports in Looker\n- Built executive reports in Looker Studio/)
})

test("a draft never turns a keyword mention into a claim of experience", () => {
  const note = "No experience with SQL, Python or Spark"
  const text = "Sam\nExperience\n- " + note
  const match = matchResume(text, ["SQL", "Python", "Spark"])
  assert.equal(match.present.length, 3)
  const draft = draftResume(text, a.title, match)
  assert.ok(draft.includes(note))
  assert.doesNotMatch(draft.replace(note, ""), /SQL|Python|Spark|Relevant skills/)
})

test("résumé preview keeps contact details and groups headings and inline skills", async () => {
  const file = new File(
    ["Sam\r\nsam@example.org\r\nSkills: Python, SQL\r\nWork Experience\r\n- Built dashboards\r\nEducation\r\nExample College"],
    "resume.TXT",
  )
  const text = await readResume(file, new AbortController().signal)
  assert.deepEqual(resumeSections(text), [
    { title: "", lines: ["Sam", "sam@example.org"] },
    { title: "Skills", lines: ["Python, SQL"] },
    { title: "Work Experience", lines: ["- Built dashboards"] },
    { title: "Education", lines: ["Example College"] },
  ])
  assert.deepEqual(matchResume(text, ["SQL", "Excel"]).present, ["SQL"])
})

test("résumé picker rejects unusable files and discards cancelled reads", async () => {
  const controller = new AbortController()
  const read = (file: File) => readResume(file, controller.signal)
  await assert.rejects(read(new File(["invalid"], "resume.doc")), /PDF, DOCX or TXT/)
  await assert.rejects(read(new File([], "empty.txt")), /empty/)
  await assert.rejects(read(new File(["   "], "blank.txt")), /readable text/)
  await assert.rejects(read(new File(["x".repeat(40001)], "long.txt")), /40,000/)
  await assert.rejects(read(new File([new Uint8Array(fileLimit + 1)], "large.pdf")), /5 MB/)
  controller.abort()
  await assert.rejects(read(new File(["Sam"], "resume.txt")), { name: "AbortError" })
})

test("draft keeps history, prioritizes matching bullets, and avoids invented skills", () => {
  const text =
    "Sam\nsam@example.org\nFirst role\n- Led sprint reviews\n- Monitored SQL data loads in Airflow\nSecond role\n- Used NoSQL and TypeScript"
  const match = matchResume(text, a.skills)
  assert.deepEqual(match.present, ["SQL", "Airflow"])
  assert.deepEqual(match.missing, ["Power BI"])
  assert.deepEqual(matchResume("NoSQL", ["SQL"]).present, [])
  const draft = draftResume(text, a.title, match)
  assert.ok(draft.startsWith("Sam\nsam@example.org"))
  assert.ok(!draft.includes("Power BI"))
  assert.ok(
    draft.includes(
      "First role\n- Monitored SQL data loads in Airflow\n- Led sprint reviews\nSecond role",
    ),
  )
  assert.equal(draft.split("Monitored").length, 2)
})
