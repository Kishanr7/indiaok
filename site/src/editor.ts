import { $, esc, icon } from "./common"
import type { Job } from "./jobs"
import { matchResume, draftResume } from "./tailor"

const dialog = $<HTMLDialogElement>("dialog")

export function tailor(job: Job) {
  $("#panel").innerHTML = `<div class="row modal-title">
    <h2 id="modal-title">Tailor your résumé</h2>
    <button class="icon" id="close" aria-label="Close and clear résumé">${icon("close")}</button>
  </div>
  <p class="context">${esc(job.title)} · ${esc(job.company)}</p>
  <p>Paste your résumé to compare it with skills in this listing. Your text stays in this tab and clears when you close this window.</p>
  <form id="compare">
    <label for="resume">Current résumé</label>
    <textarea id="resume" placeholder="Your name and contact details, experience, skills and education…" rows="8" required maxlength="40000" autocomplete="off" spellcheck="false"></textarea>
    <label for="terms">Skills from the posting</label>
    <textarea id="terms" rows="3" maxlength="600" placeholder="Add skills from the role, separated by commas">${esc(job.skills.join(", "))}</textarea>
    <button class="primary">${icon("file")} Match and tailor</button>
  </form>
  <section id="draft" hidden></section>`
  $("#close").onclick = () => dialog.close()
  dialog.onclose = () => {
    $("#panel").replaceChildren()
    $("#printout")?.remove()
  }
  const form = $<HTMLFormElement>("#compare"),
    draft = $("#draft")
  const resume = $<HTMLTextAreaElement>("#resume")
  form.onsubmit = (e) => {
    e.preventDefault()
    if (!resume.value.trim()) {
      resume.focus()
      return
    }
    const terms = [
      ...new Set(
        $<HTMLTextAreaElement>("#terms")
          .value.split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      ),
    ]
    const match = matchResume(resume.value, terms)
    form.hidden = true
    draft.innerHTML = `<div class="score">${match.present.length} of ${terms.length} terms mentioned</div>
      <p><strong>In both</strong> · ${esc(match.present.join(", ") || "No matching terms")}</p>
      <p><strong>Not found</strong> · ${esc(match.missing.join(", ") || "None")}</p>

      ${match.highlights.length ? `<details><summary>Relevant lines from your résumé</summary><ul>${match.highlights.map((s) => `<li>${esc(s)}</li>`).join("")}</ul></details>` : ""}
      <p>Keep only skills you can demonstrate. Check the order of your experience and add measured results where you have them.</p>
      <label for="edit">Your editable draft</label>
      <textarea id="edit" rows="10" autocomplete="off" spellcheck="false"></textarea>
      <div class="row actions"><button class="primary" id="download">${icon("download")} Download TXT</button>
      <button class="secondary" id="print">Print / Save PDF</button>
      <button class="text" id="back">Edit inputs</button></div>`
    const edit = $<HTMLTextAreaElement>("#edit")
    edit.value = draftResume(resume.value, job.title, match)
    draft.hidden = false
    edit.focus({ preventScroll: true })
    dialog.scrollTop = 0
    $("#back").onclick = () => {
      draft.hidden = true
      form.hidden = false
      resume.focus()
    }
    $("#download").onclick = () => {
      const url = URL.createObjectURL(new Blob([edit.value], { type: "text/plain;charset=utf-8" }))
      const link = document.createElement("a")
      link.href = url
      link.download = "Resume-" + job.company.replace(/[^\w.-]+/g, "-") + ".txt"
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
    $("#print").onclick = () => {
      const page = document.createElement("div")
      page.id = "printout"
      page.textContent = edit.value
      document.body.append(page)
      window.print()
      page.remove()
    }
  }
  dialog.showModal()
  resume.focus()
}
