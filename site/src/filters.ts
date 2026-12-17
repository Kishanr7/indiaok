import { $, esc, icon } from "./common"
import { filterJobs, international, type Flags, type Job } from "./jobs"

const form = $<HTMLFormElement>("#filters")
const sheet = $<HTMLDialogElement>("#sheet")
const query = $<HTMLInputElement>("[name=q]")
const sort = $<HTMLSelectElement>("[name=sort]")
const choices = Array.from(form.querySelectorAll<HTMLInputElement>("input"))
const roles = choices.filter(input => input.name === "role")
const roleToggle = $("#role-toggle")
const params = new URLSearchParams(location.search)

export function initFilters(render: () => void) {
  query.value = (params.get("q") || "").slice(0, 100)
  sort.value = params.get("sort") || ""
  if (sort.selectedIndex < 0) sort.selectedIndex = 0
  for (const option of choices) {
    if (params.getAll(option.name).includes(option.value)) option.checked = true
  }
  function sync(removeJob = true) {
    if (removeJob) params.delete("job")
    for (const key of ["q", "sort", "days", "level", "eligibility", "role", "international"]) params.delete(key)
    for (const [key, value] of new FormData(form)) {
      const text = String(value).trim()
      if (key === "sort" && text === "match") continue // The recipient won't have this résumé.
      if (text && !(key === "days" && text === "30")) params.append(key, text)
    }
    history.replaceState(null, "", location.pathname + (params.size ? "?" + params : ""))
    render()
  }

  let previousSort = sort.value
  const bestMatch = () => sort.value === "match"
  function setMatching(active: boolean) {
    if (active) {
      if (!bestMatch()) previousSort = sort.value
      if (!sort.querySelector('[value="match"]')) sort.add(new Option("Best match", "match"), 0)
      sort.value = "match"
    } else {
      if (bestMatch()) sort.value = previousSort
      sort.querySelector('[value="match"]')?.remove()
    }
    sync(active)
  }

  function clear() {
    const keep = bestMatch()
    form.reset()
    sort.value = keep ? "match" : ""
    sync()
    if (!sheet.open) query.focus()
  }
  $("#clear").onclick = clear
  let allRoles = false
  roleToggle.onclick = () => {
    allRoles = !allRoles
    render()
  }
  form.oninput = () => sync()
  query.oninput = () => sync()
  sort.onchange = () => sync(false)
  $("#open-filters").onclick = () => {
    sheet.append(form)
    sheet.showModal()
    sheet.scrollTop = 0
  }
  sheet.onclose = () => $("#sidebar").append(form)
  const wide = matchMedia("(min-width: 900px)")
  wide.onchange = () => {
    if (wide.matches && sheet.open) sheet.close()
  }
  $("#close-filters").onclick = () => sheet.close()
  form.onsubmit = (e) => {
    e.preventDefault()
    if (sheet.open) sheet.close()
    $("#jobs").scrollIntoView()
    $("#results").focus({ preventScroll: true })
  }
  $("#active").onclick = (e) => {
    const button = (e.target as Element).closest("button")
    if (!button) return
    const key = button.dataset.key
    if (key === "q") query.value = ""
    if (key === "all") return clear()
    for (const input of choices) {
      if (input.name !== key) continue
      if (input.type === "radio") input.checked = input.defaultChecked
      else if (input.value === button.dataset.value) input.checked = false
    }
    sync()
    if (!sheet.open) query.focus({ preventScroll: true })
  }

  function summary(jobs: Job[], flags: Flags, now: number, count: number) {
    const withoutRole = new URLSearchParams(params)
    withoutRole.delete("role")
    const pool = filterJobs(jobs, withoutRole, flags, now)
    const counts = new Map<string, number>()
    for (const job of pool) {
      for (const role of job.roles) counts.set(role, (counts.get(role) || 0) + 1)
    }
    // Keep the labels in alphabetical order, even as the busiest categories change.
    const total = (input: HTMLInputElement) => counts.get(input.value) || 0
    const top = [...roles].sort((a, b) => total(b) - total(a)).slice(0, 6)
    for (const input of roles) {
      const label = input.parentElement!
      label.querySelector("small")!.textContent = String(total(input))
      label.hidden = !allRoles && !input.checked && !top.includes(input)
    }
    roleToggle.hidden = false
    roleToggle.setAttribute("aria-expanded", String(allRoles))
    roleToggle.querySelector("span")!.textContent = allRoles ? "Show fewer" : `Show all ${roles.length}`
    const allEmployers = new URLSearchParams(params)
    allEmployers.delete("international")
    const abroad = filterJobs(jobs, allEmployers, flags, now).filter(international).length
    const chips: string[] = []
    const add = (key: string, value: string, label: string) =>
      chips.push(
        `<button class="chip" data-key="${key}" data-value="${esc(value)}" aria-label="Remove ${esc(label)}">${esc(label)} ${icon("close")}</button>`,
      )
    if (params.has("job")) add("job", "", "Single listing")
    if (params.has("q")) add("q", "", params.get("q")!)
    for (const input of choices) {
      const label = input.parentElement!
      if (input.name === "international") label.querySelector("small")!.textContent = String(abroad)
      if (input.checked && params.getAll(input.name).includes(input.value)) {
        const text = Array.from(label.childNodes)
          .filter((n) => n.nodeType === Node.TEXT_NODE)
          .map((n) => n.textContent)
          .join("")
          .trim()
        add(input.name, input.value, text)
      }
    }
    $("#clear").hidden = !chips.length
    $("#number").textContent = chips.length ? String(chips.length) : ""
    $("#active").innerHTML = chips.length
      ? chips.join("") + '<button class="text" data-key="all">Clear all</button>'
      : ""
    $("#show").textContent = `Show ${count} ${count === 1 ? "job" : "jobs"}`
  }
  function bySkill(skill: string) {
    query.value = skill
    sync()
    $("#jobs").scrollIntoView()
  }
  sync(false)
  return { params, summary, bySkill, setMatching, bestMatch }
}
