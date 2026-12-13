import { $, esc, icon, layout, persist } from "./common"
import {
  filterJobs,
  indiaDate,
  posted,
  relative,
  type Job,
  type Meta,
  type Flag,
  type Flags,
} from "./jobs"
import { tailor } from "./editor"

layout()
const narrow = window.matchMedia("(max-width: 430px)")
function compactOptions() {
  document.querySelectorAll<HTMLOptionElement>("option[data-compact]").forEach((option) => {
    option.label = narrow.matches ? option.dataset.compact! : option.text
  })
}
compactOptions()
narrow.addEventListener("change", compactOptions)
const form = $<HTMLFormElement>("#filters"),
  results = $("#results")
const params = new URLSearchParams(location.search)
const view = params.get("view")
let jobs: Job[] = [],
  flags: Flags = {},
  meta: Meta
try {
  flags = JSON.parse(localStorage.getItem("indiaok-jobs") || "{}") || {}
} catch {
  /* session only */
}

for (const field of Array.from(form.elements)) {
  if (field instanceof HTMLInputElement || field instanceof HTMLSelectElement) {
    field.value = params.get(field.name) || field.value
    if (field instanceof HTMLSelectElement && field.selectedIndex < 0) {
      field.selectedIndex = 0
      params.delete(field.name)
    }
  }
}
const stamp = (n: number) =>
  new Date(n).toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Kolkata",
  }) + " IST"
const companyIcon = (company: string) =>
  esc(
    company
      .replace(/[^A-Za-z0-9]/g, "")
      .slice(0, 2)
      .toUpperCase(),
  )
const sourceLabels: Record<string, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
  workable: "Workable",
  smartrecruiters: "SmartRecruiters",
}

function card(j: Job, now: number) {
  const saved = !!flags[j.id]?.saved,
    applied = !!flags[j.id]?.applied
  const india = j.eligibility === "india_ok"
  const when = posted(j)
  const employment = j.employment.replace("FullTime", "Full-time").replace("PartTime", "Part-time")
  const tags = j.skills.map(
    (skill) => `<button class="skill" data-skill="${esc(skill)}">${esc(skill)}</button>`,
  )
  const more = tags.length - 4
  const expanded = expandedIds.has(j.id)
  return `<article class="card" data-id="${esc(j.id)}">
    <div class="company-logo" aria-hidden="true">${companyIcon(j.company)}</div>
    <div class="card-info">
      <div class="byline">
        <strong>${esc(j.company)}</strong><span>·</span>
        <time title="${stamp(when)}" datetime="${new Date(when).toISOString()}">${j.posted_at ? "Posted" : "First seen"} ${relative(when, now)}</time>
        ${employment ? `<span class="employment">· &nbsp;${esc(employment)}</span>` : ""}
      </div>
      <h3>${esc(j.title)}</h3>
      <div class="proof">
        <span class="badge">${icon(india ? "confirmed" : "globe")}${india ? "India eligible" : "Wider region"}</span>
        <span class="quote"><q>${esc(j.evidence)}</q> <span>· Remote · ${esc(sourceLabels[j.source] || j.source)}</span></span>
      </div>
      ${j.salary ? `<p>${esc(j.salary)}</p>` : ""}
      ${(j.conditions || []).map((note) => `<p class="condition"><q>${esc(note)}</q></p>`).join("")}
      ${
        tags.length
          ? `<div class="skills">${tags.slice(0, expanded ? tags.length : 4).join("")}
        ${more > 0 ? `<button data-action="more" aria-expanded="${expanded}" class="skill more">${expanded ? "Show less" : "+" + more + " more"}</button>` : ""}</div>`
          : ""
      }
    </div>
    <div class="row card-tools">
      <button class="icon" data-action="link" title="Copy job link" aria-label="Copy link to ${esc(j.title)}">${icon("link")}</button>
      <button class="icon save" data-action="saved" aria-pressed="${saved}" title="${saved ? "Remove saved job" : "Save job"}" aria-label="Save ${esc(j.title)} at ${esc(j.company)}">${icon("save")}</button>
    </div>
    <div class="card-actions">
      <a class="primary" href="${esc(j.apply_url)}" target="_blank" rel="noopener noreferrer">Apply on company site ${icon("open")}</a>
      <div class="row secondary-actions">
        <button class="text" data-action="tailor">${icon("file")}Tailor résumé</button>
        <button class="text" data-action="applied" aria-pressed="${applied}" title="${applied ? "Undo applied" : "Mark as applied"}">${icon(applied ? "confirmed" : "check")}${applied ? "Applied" : "Mark applied"}</button>
      </div>
    </div>
  </article>`
}
const expandedIds = new Set<string>()
let toastTimer: number
function toast(message: string) {
  $("#toast").textContent = message
  clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => ($("#toast").textContent = ""), 2600)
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
  const now = Date.now()
  const recent = filterJobs(jobs, new URLSearchParams(), flags, now)
  const today = recent.filter((j) => indiaDate(posted(j)) === indiaDate(now)).length
  const last = Date.parse(meta.last_run)
  $("#stats").innerHTML =
    `<strong><i></i>${today} new today</strong><span class="dot">·</span><time title="${stamp(last)}" datetime="${esc(meta.last_run)}">Updated ${relative(last, now)}</time>`
  const filtered = filterJobs(recent, params, flags, now)
  const kind = view === "saved" ? "Saved" : view === "applied" ? "Applied" : "Open"
  $("#count").innerHTML = `${kind} jobs <span>${filtered.length}</span>`
  $("#clear").hidden = !["q", "days", "level", "eligibility", "job"].some((k) => params.has(k))
  const notice = $("#notice")
  const alerts = []
  if (meta.failures.length)
    alerts.push(
      "Couldn’t check " +
        meta.failures.map((f) => f.company).join(", ") +
        ". Their listings are hidden.",
    )
  if (now - last > 86400000)
    alerts.push("This snapshot is over a day old. Confirm the opening on the employer’s site.")
  notice.hidden = !alerts.length
  notice.textContent = alerts.join(" ")
  const empty = params.has("job")
    ? "This opening is no longer in the current results."
    : !$("#clear").hidden
      ? "No jobs match these filters."
      : view === "saved"
        ? "Bookmark an opening to see it here."
        : view === "applied"
          ? "Mark a job as applied to track it here."
          : "No fresh openings met the eligibility rules this time."
  results.innerHTML =
    filtered.map((job) => card(job, now)).join("") ||
    `<div class="empty"><h3>${empty}</h3><a href="/">View all jobs</a></div>`
  results.setAttribute("aria-busy", "false")
  if (view === "saved" || view === "applied")
    results.insertAdjacentHTML(
      "beforeend",
      `<p class="local">Saved on this device only. Closed or expired roles disappear from this list.</p>`,
    )
}

function sync() {
  params.delete("job")
  for (const [key, val] of new FormData(form)) {
    if (val && !(key === "days" && val === "30")) params.set(key, String(val))
    else params.delete(key)
  }
  history.replaceState(null, "", location.pathname + (params.size ? "?" + params : ""))
  display()
}
form.addEventListener("input", sync)
form.addEventListener("submit", (e) => {
  e.preventDefault()
  sync()
})
$<HTMLSelectElement>("[name=sort]").onchange = sync
$("#clear").onclick = () => {
  form.reset()
  sync()
  $<HTMLInputElement>("[name=q]").focus()
}
$("#share").onclick = () => share(location.href)
results.onclick = (e) => {
  const button = (e.target as Element).closest("button")
  if (!button) return
  const job = jobs.find((j) => j.id === button.closest("article")?.dataset.id)
  if (!job) return
  const action = button.dataset.action
  if (button.dataset.skill) {
    $<HTMLInputElement>("[name=q]").value = button.dataset.skill
    sync()
    $("#jobs").scrollIntoView()
    return
  }
  if (action === "link") return share(location.origin + "/?job=" + encodeURIComponent(job.id))
  if (action === "tailor") return tailor(job)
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
    const [items, stats] = await Promise.all(
      ["jobs", "meta"].map(async (key) => {
        const res = await fetch("/data/" + key + ".json", { cache: "no-cache" })
        if (!res.ok) throw new Error("Feed unavailable")
        return res.json()
      }),
    )
    jobs = items.filter((j: Job) => /^https:\/\//.test(j.apply_url))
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
