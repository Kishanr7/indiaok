import { test } from "node:test"
import assert from "node:assert/strict"
import { day, filterJobs, historyLine, indiaDate, relative, type Job } from "../site/src/jobs"
import { draftResume, matchResume } from "../site/src/tailor"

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
