import { $ } from "./common"
import type { Job } from "./jobs"
import { readResume, type ResumeFile } from "./resume"
import { bestMatchesFirst, matchJobs } from "./tailor"

export function initMatcher(setMatching: (active: boolean) => void) {
  const input = $<HTMLInputElement>("#match-file")
  const pick = $<HTMLButtonElement>("#match-pick")
  const label = $("#match-label")
  const upload = label.textContent!
  const remove = $("#match-remove")
  const name = $("#match-name")
  const help = $("#match-help")
  const hint = help.textContent
  const status = $("#match-status")
  const info = $<HTMLDetailsElement>("#match-info")
  const summary = info.querySelector("summary")!
  const recovery = $("#match-recovery")
  let reading: AbortController | undefined
  let resume: ResumeFile | undefined
  let index: ReturnType<typeof matchJobs> | undefined
  let jobs: Job[] = []

  function updateJobs(items: Job[], fileChanged = false) {
    const wasAvailable = !!index?.skills.size
    jobs = items
    index = resume && matchJobs(resume.text, jobs)
    const skills = index ? [...index.skills].sort() : []
    const available = skills.length > 0
    $("#skill-count").textContent = `${skills.length} ${skills.length === 1 ? "skill" : "skills"} found in your résumé`
    $("#match-skills").replaceChildren(...skills.map(skill => {
      const item = document.createElement("li")
      item.textContent = skill
      return item
    }))
    info.hidden = !available
    recovery.hidden = !resume || available || !jobs.length
    if (fileChanged || wasAvailable !== available) setMatching(available)
  }

  function use(file?: ResumeFile) {
    reading?.abort()
    resume = file
    input.value = ""
    name.hidden = !resume
    name.textContent = name.title = file?.name || ""
    label.textContent = resume ? "Change" : upload
    pick.setAttribute("aria-label", resume ? "Change résumé" : upload)
    remove.hidden = !resume
    help.textContent = resume ? "On this page only" : hint
    info.open = false
    $("#match-count").textContent = ""
    status.textContent = ""
    updateJobs(jobs, true)
    const next = !info.hidden ? summary : !recovery.hidden ? recovery : pick
    next.focus({ preventScroll: true })
    // Bring the first comparison into view while keeping the file controls nearby.
    if (resume) $(".search").scrollIntoView({ block: "start" })
    next.scrollIntoView({ block: "nearest" })
  }

  pick.onclick = () => input.click()
  remove.onclick = () => use()
  input.onchange = async () => {
    const file = input.files?.[0]
    input.value = ""
    if (!file) return
    reading?.abort()
    reading = new AbortController()
    const { signal } = reading
    status.textContent = "Reading your résumé…"
    try {
      const text = await readResume(file, signal)
      if (!signal.aborted) use({ name: file.name, text })
    } catch (error) {
      if (!signal.aborted) status.textContent = (error instanceof Error ? error.message : "Try another file.")
        + (resume ? " Still using your previous résumé." : "")
    }
  }

  function rank(filtered: Job[], bestMatch: boolean) {
    if (!index?.skills.size) return
    const { matches } = index
    const count = filtered.filter(job => matches.get(job.id)!.shared.length).length
    $("#match-count").textContent = !count ? "No shared skills in these results"
      : `${count} ${count === 1 ? "job" : "jobs"} with matching skills`
    if (bestMatch && count) bestMatchesFirst(filtered, matches)
  }

  return {
    updateJobs, use, rank,
    get resume() { return resume },
    get skillCount() { return index?.skills.size || 0 },
    match: (job: Job) => index?.matches.get(job.id),
  }
}
