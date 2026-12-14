import { $ } from "./common"
import type { Job } from "./jobs"
import { readResume, type ResumeFile } from "./resume"
import { bestMatchesFirst, matchJobs } from "./tailor"

export function initMatcher(setMatching: (active: boolean) => void) {
  const input = $<HTMLInputElement>("#match-file")
  const pick = $<HTMLButtonElement>("#match-pick")
  const remove = $("#match-remove")
  const status = $("#match-status")
  const info = $<HTMLDetailsElement>("#match-info")
  const summary = info.querySelector("summary")!
  let reading: AbortController | undefined
  let resume: ResumeFile | undefined
  let index: ReturnType<typeof matchJobs> | undefined
  let jobs: Job[] = []

  function updateJobs(items: Job[]) {
    jobs = items
    index = resume && matchJobs(resume.text, jobs)
    $("#match-skills").textContent = index?.skills.size
      ? "Skills found in your résumé: " + [...index.skills].join(", ") + "."
      : ""
  }

  function use(file?: ResumeFile) {
    reading?.abort()
    resume = file
    updateJobs(jobs)
    input.value = ""
    $("#match-label").textContent = resume ? "Change résumé" : "Upload résumé to match jobs"
    remove.hidden = !resume
    $("#match-help").textContent = resume ? "Cleared on reload" : "PDF, DOCX or TXT · Stays on your device"
    info.open = false
    info.hidden = !resume
    status.textContent = ""
    setMatching(!!resume)
    if (resume) {
      pick.scrollIntoView({ block: "nearest" })
      summary.focus({ preventScroll: true })
    } else {
      summary.textContent = ""
      pick.focus({ preventScroll: true })
    }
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
    if (!index) return
    const { skills, matches } = index
    const count = filtered.filter(job => matches.get(job.id)!.shared.length).length
    const message = !skills.size ? "No recognised skills found"
      : !count ? "No shared skills in these results"
      : `${count} ${count === 1 ? "job" : "jobs"} with matching skills`
    summary.textContent = message + " · Details"
    if (bestMatch && count) bestMatchesFirst(filtered, matches)
  }

  return {
    updateJobs, use, rank,
    get resume() { return resume },
    match: (job: Job) => index?.matches.get(job.id),
  }
}
