import { $, esc, icon, layout, persist } from "./common"
import {
  filterJobs,
  clearSuggestion,
  pageSize,
  historyLine,
  indiaDate,
  posted,
  relative,
  type Job,
  type Meta,
  type Flag,
  type Flags,
} from "./jobs"
import { initFilters } from "./filters"
import { initMatcher } from "./matcher"
import { tailor } from "./editor"

layout()
const results = $("#results")
const compactCards = matchMedia("(max-width: 599px)")
let visible = pageSize
let currentFilter = ""
let jobs: Job[] = [],
  flags: Flags = {},
  meta: Meta
const { params, summary, bySkill, setMatching, bestMatch } = initFilters(display)
const matcher = initMatcher(active => {
  visible = pageSize
  setMatching(active)
})
const view = params.get("view")
try {
  flags = JSON.parse(localStorage.getItem("indiaok-jobs") || "{}") || {}
} catch {
  /* session only */
}

const stamp = (n: number) =>
  new Date(n).toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Kolkata",
  }) + " IST"
const sourceLabels: Record<string, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  lever_eu: "Lever",
  personio: "Personio",
  recruitee: "Recruitee",
  pinpoint: "Pinpoint",
  jazzhr: "JazzHR",
  teamtailor: "Teamtailor",
  breezy: "Breezy HR",
  manatal: "Manatal",
  rippling: "Rippling",
  ashby: "Ashby",
  workable: "Workable",
  smartrecruiters: "SmartRecruiters",
}

function appliedLabel(applied: boolean) {
  return applied ? `${icon("confirmed")}Applied` : `${icon("check")}Mark as applied`
}

function card(j: Job, now: number) {
  const saved = !!flags[j.id]?.saved,
    applied = !!flags[j.id]?.applied
  const india = j.eligibility === "india_ok"
  const unclear = j.eligibility === "unclear"
  const when = posted(j)
  const employment = j.employment.replace("FullTime", "Full-time").replace("PartTime", "Part-time")
  const match = matcher.match(j)
  const tags = (match ? [...match.shared, ...match.other] : j.skills).map(skill => {
    const shared = match?.shared.includes(skill)
    const check = shared ? icon("check") + '<span class="sr-only">On your résumé: </span>' : ""
    return `<button class="skill${shared ? " shared" : ""}" data-skill="${esc(skill)}"
      title="Search for ${esc(skill)}">${check}${esc(skill)}</button>`
  })
  const score = !match ? "" : match.score < 0 ? '<p class="terms">No skills listed</p>' :
    `<p class="match-score">
      <strong>${Math.round(match.score * 100)}% skill match</strong>
      <span>${match.shared.length} shared · ${match.shared.length + match.other.length} listed · ${matcher.skillCount} on résumé</span>
    </p>`
  const expanded = expandedIds.has(j.id)
  const via = j.source === "jobiba" ? "Jobiba.com"
    : j.source === "remotefirstjobs" ? "Remote First Jobs" : j.via
  const source = esc(via || sourceLabels[j.source] || j.source)
  const creditURL = j.source === "himalayas" ? "https://himalayas.app/" : j.apply_url
  const credit = j.source === "jobiba"
    ? `<span class="credit"><a href="${esc(creditURL)}">Source: Jobiba.com</a></span>`
    : via ? `<span class="credit">via <a href="${esc(creditURL)}">${source}</a></span>` : ""
  const quoted = `<q>${esc(j.evidence)}</q>`
  const evidence = unclear
    ? j.location
      ? `Listed location: <q>${esc(j.location)}</q>`
      : "No hiring location confirmed."
    : j.source === "himalayas" && j.evidence === "Worldwide"
      ? "Himalayas lists no country restrictions."
    : j.evidence === "India"
      ? `${source} lists ${quoted} as a remote location.`
      : quoted
  const badge = unclear
    ? '<span class="badge uncertain">Eligibility unclear</span>'
    : `<span class="badge">${icon(india ? "confirmed" : "globe")}${india ? "India eligible" : "APAC or worldwide"}</span>`
  const conditions = j.conditions || []
  const years = conditions.join(" ").match(/\b\d{1,2}(?:\s*(?:[-–]|to)\s*\d{1,2})?\+?\s+years?\b/i)?.[0]
  const hours = conditions.find((note) =>
    /working hours|work schedule|business hours|overlap/i.test(note),
  )
  const extra = tags.length > 3 || conditions.some((line) => line !== hours)
  const label = esc(j.title + " at " + j.company)
  const mark = `<button class="text mark" data-action="applied" aria-pressed="${applied}" title="${applied ? "Undo applied" : "Mark as applied"}">${appliedLabel(applied)}</button>`
  const edit = `<button class="secondary" data-action="tailor">${icon("file")}Tailor résumé</button>`
  const apply = `<a class="primary" href="${esc(j.apply_url)}" target="_blank" rel="noopener noreferrer">Apply on ${via ? source : "company site"} ${icon("open")}</a>`
  return `<article class="card" data-id="${esc(j.id)}">
    <div class="card-top">
      <h3>${esc(j.title)}</h3>
      <div class="card-tools">
        ${compactCards.matches ? "" : mark}
        <button class="icon" data-action="link" title="Copy job link" aria-label="Copy link to ${label}">${icon("link")}</button>
        <button class="icon save" data-action="saved" aria-pressed="${saved}" title="${saved ? "Remove saved job" : "Save job"}" aria-label="Save ${label}">${icon("save")}</button>
      </div>
    </div>
    <div class="company">
      <strong>${esc(j.company)}</strong>
      <time title="${stamp(when)}" datetime="${new Date(when).toISOString()}">${j.posted_at ? "Posted" : "First seen"} ${relative(when, now)}</time>
      ${[employment, years ? years + " of experience" : "", j.salary].filter(Boolean).map(part => `<span>${esc(part!)}</span>`).join("")}
    </div>
    <div class="proof">${badge}
      <span class="quote">${evidence}</span></div>
    <p class="terms">${[credit, j.hq ? "HQ in " + esc(j.hq) : "", esc(historyLine(j.history))].filter(Boolean).join(" · ")}</p>
    ${hours ? `<p class="terms">${esc(hours)}</p>` : ""}
    ${
      expanded
        ? conditions
            .filter((note) => note !== hours)
            .map((note) => `<p class="condition"><q>${esc(note)}</q></p>`)
            .join("")
        : ""
    }
    ${score}
    <div class="card-bottom">
      <div class="skills">${tags.slice(0, expanded ? tags.length : 3).join("")}
      ${extra ? `<button class="text more" data-action="more" aria-expanded="${expanded}">${expanded ? "Show less" : tags.length > 3 ? "+" + (tags.length - 3) + " more" : "More details"}</button>` : ""}</div>
      <div class="card-actions">
        ${compactCards.matches ? apply + edit + mark : edit + apply}
      </div>
    </div>
  </article>`
}
const expandedIds = new Set<string>()
let toastTimer: number
function toast(message: string) {
  const notice = $("#toast")
  notice.textContent = message
  notice.toggleAttribute("data-visible", true)
  clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => notice.removeAttribute("data-visible"), 2600)
}
async function share(url: string) {
  try {
    await navigator.clipboard.writeText(url)
    toast("Link copied")
  } catch {
    window.prompt("Copy this link", url)
  }
}
function display() {
  if (!meta) return
  if (currentFilter !== params.toString()) {
    currentFilter = params.toString()
    visible = pageSize
  }
  const now = Date.now()
  const recent = filterJobs(jobs, new URLSearchParams(), flags, now)
  const today = recent.filter((j) => indiaDate(posted(j)) === indiaDate(now)).length
  const last = Date.parse(meta.last_run)
  $("#stats").innerHTML =
    `<span><i></i>${today} new today</span><span>${meta.companies_checked} boards checked</span><time title="${stamp(last)}" datetime="${esc(meta.last_run)}">Updated ${relative(last, now)}</time>`
  const filtered = filterJobs(jobs, params, flags, now)
  matcher.rank(filtered, bestMatch())
  const kind = view === "saved" ? "saved" : view === "applied" ? "applied" : "open"
  $("#count").textContent = `${filtered.length} ${kind} ${filtered.length === 1 ? "job" : "jobs"}`
  summary(jobs, flags, now, filtered.length)
  const notice = $("#notice")
  const alerts = []
  if (params.get("eligibility") === "unclear")
    alerts.push(
      "Check with the employer before applying. Remote work from India isn’t confirmed." +
      (bestMatch() ? "" : " Companies that previously listed remote roles in India appear first."),
    )
  if (meta.failures.length)
    alerts.push(
      "Couldn’t check " +
        meta.failures.map((f) => f.company).join(", ") +
        ". Their listings are hidden.",
    )
  if (now - last > 86400000)
    alerts.push("We last checked these jobs over a day ago. Check the employer’s site before applying.")
  notice.hidden = !alerts.length
  notice.textContent = alerts.join(" ")
  const empty = params.has("job")
    ? "This opening is no longer in the current results."
    : !$("#clear").hidden
      ? "No jobs match. " + clearSuggestion(jobs, params, flags, now)
      : view === "saved"
        ? "Use the bookmark on a job to save it here."
        : view === "applied"
          ? "Choose “Mark as applied” on a job to track it here."
          : "No open jobs from the past 30 days match right now."
  results.innerHTML =
    filtered.slice(0,visible).map((job) => card(job, now)).join("") ||
    `<div class="empty"><h3>${empty}</h3><a href="/">View all jobs</a></div>`
  if (filtered.length > visible) {
    results.insertAdjacentHTML("beforeend", `<button class="secondary load-more" data-action="next">Show more (${filtered.length-visible} remaining)</button>`)
  }
  results.setAttribute("aria-busy", "false")
  if (view === "saved" || view === "applied")
    results.insertAdjacentHTML(
      "beforeend",
      `<p class="local">This list stays in your browser. Select Older to find saved jobs from 31–60 days ago.</p>`,
    )
}

// Keep keyboard traversal in visual order when the card actions move on mobile.
compactCards.onchange = display
$("#share").onclick = () => share(location.href)
results.onclick = (e) => {
  const button = (e.target as Element).closest("button")
  if (!button) return
  if (button.dataset.action === "next") {
    const start = visible
    visible += pageSize
    display()
    const first = results.querySelectorAll("article")[start]
    first.tabIndex = -1
    first.focus({ preventScroll: true })
    return
  }
  const job = jobs.find((j) => j.id === button.closest("article")?.dataset.id)
  if (!job) return
  const action = button.dataset.action
  if (button.dataset.skill) return bySkill(button.dataset.skill)
  if (action === "link") {
    const link = new URLSearchParams({ job: job.id })
    if (job.eligibility === "unclear") link.set("eligibility", "unclear")
    if (params.get("days") === "60") link.set("days","60")
    return share(location.origin + "/?" + link)
  }
  if (action === "tailor") return tailor(job, matcher.resume, matcher.use)
  if (action === "saved" || action === "applied") {
    const key: Flag = action
    const state = (flags[job.id] ||= {})
    state[key] = !state[key]
    const stored = persist("indiaok-jobs", JSON.stringify(flags))
    toast(
      !stored
        ? "Changes last for this tab only"
        : action === "saved"
          ? state.saved
            ? "Job saved"
            : "Removed from saved jobs"
          : state.applied
            ? "Marked as applied"
            : "Applied status removed",
    )
    // Preserve focus and hover on the current card unless it leaves the filtered list.
    if (view !== action || state[key]) {
      const pressed = state[key]
      button.setAttribute("aria-pressed", String(pressed))
      if (action === "saved") {
        button.title = pressed ? "Remove saved job" : "Save job"
      } else {
        button.title = pressed ? "Undo applied" : "Mark as applied"
        button.innerHTML = appliedLabel(pressed)
      }
      return
    }
    const index = Array.from(results.children).indexOf(button.closest("article")!)
    display()
    const remaining = results.querySelectorAll<HTMLButtonElement>(`[data-action="${action}"]`)
    const next = remaining[Math.min(index, remaining.length - 1)] ?? results
    next.focus({ preventScroll: true })
    return
  }
  if (action === "more") {
    if (expandedIds.has(job.id)) expandedIds.delete(job.id)
    else expandedIds.add(job.id)
  }
  display()
  const updated = results.querySelector<HTMLButtonElement>(
    `[data-id="${CSS.escape(job.id)}"] [data-action="${action}"]`,
  )
  updated?.focus({ preventScroll: true })
}

async function load() {
  try {
    const [items, stats, pending, older] = await Promise.all(
      ["jobs", "meta", "unclear", "older"].map(async (key) => {
        const res = await fetch("/data/" + key + ".json", { cache: "no-cache" })
        if (key === "older" && !res.headers.get("content-type")?.includes("application/json")) return []
        if (!res.ok) throw new Error("Feed unavailable")
        return res.json()
      }),
    )
    jobs = [...items, ...pending, ...older]
      .filter((j: Job) => /^https:\/\//.test(j.apply_url))
      .map((j: Job) => ({ ...j, roles: j.roles || [] }))
    matcher.updateJobs(jobs)
    meta = stats
    display()
  } catch {
    if (meta) return
    $("#stats").textContent = "Update unavailable"
    results.setAttribute("aria-busy", "false")
    results.innerHTML =
      '<div class="empty"><h3>The job index could not be loaded.</h3><button class="secondary" id="retry">Try again</button></div>'
    $("#retry").onclick = load
  }
}
void load()
setInterval(() => {
  if (
    !document.hidden &&
    !document.querySelector("dialog[open]") &&
    !results.contains(document.activeElement)
  )
    void load()
}, 300000)
