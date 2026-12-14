import { $, esc, icon } from "./common"
import type { Job } from "./jobs"
import { readResume, resumeSections, type ResumeFile } from "./resume"
import { matchResume, draftResume } from "./tailor"

const dialog = $<HTMLDialogElement>("#editor")

export function tailor(job: Job, resume: ResumeFile | undefined, matchJobs: (file: ResumeFile) => void) {
  const panel = $("#panel")
  panel.innerHTML = `<div class="row modal-title">
    <h2 id="modal-title">Tailor your résumé</h2>
    <button class="icon" id="close" aria-label="Close résumé editor">${icon("close")}</button>
  </div>
  <p class="context">${esc(job.title)} · ${esc(job.company)}</p>
  <input type="file" accept=".pdf,.docx,.txt" id="resume" hidden>
  <button class="resume-picker" id="choose">
    ${icon("upload")}
    <strong>Upload résumé</strong>
    <span>Choose a file or drop it here</span>
    <small>PDF, DOCX or TXT · Up to 5 MB</small>
  </button>
  <p role="status" id="read-status" aria-live="polite"></p>
  <div id="review" hidden></div>
  <p class="privacy">Your file stays on this device. Closing the editor clears your draft.
    A résumé used to match jobs stays on this page until you remove it or leave.</p>
  <dialog id="discard" aria-labelledby="discard-title" aria-describedby="discard-note">
    <h3 id="discard-title">Discard your edits?</h3>
    <p id="discard-note">You’ll lose the changes you made to this draft. Your original file is safe.</p>
    <form method="dialog" class="row actions">
      <button class="primary" value="keep" autofocus>Keep editing</button>
      <button class="secondary" value="discard">Discard edits</button>
    </form>
  </dialog>`

  const fileInput = $<HTMLInputElement>("#resume")
  const picker = $<HTMLButtonElement>("#choose")
  const review = $("#review")
  const status = $("#read-status")
  const discard = $<HTMLDialogElement>("#discard")
  let reading: AbortController | undefined
  let hasEdits = () => false

  function beforeDiscard(proceed: () => void) {
    if (!hasEdits()) return proceed()
    if (discard.open) return
    discard.returnValue = ""
    discard.onclose = () => {
      discard.onclose = null
      if (discard.returnValue === "discard") proceed()
      else $("#create-draft").click()
    }
    discard.showModal()
  }

  const close = () => beforeDiscard(() => dialog.close())
  $("#close").onclick = close
  dialog.oncancel = event => {
    event.preventDefault()
    close()
  }
  dialog.onclose = () => {
    reading?.abort()
    panel.replaceChildren()
    dialog.oncancel = null
    dialog.onclose = null
    $("#printout")?.remove()
  }

  function show(file: ResumeFile) {
    const { text, name } = file
    const terms = [...new Set(job.skills)]
    const match = matchResume(text, terms)
    const sections = resumeSections(text).map(({ title, lines }) =>
      `<section>${title ? `<h3>${esc(title)}</h3>` : ""}<div>${esc(lines.join("\n").trim())}</div></section>`,
    )
    review.innerHTML = `<div class="file-row">
      <strong title="${esc(name)}">${esc(name)}</strong>
      <button class="text" id="replace-file">Change file</button>
    </div>
    ${terms.length ? `<details id="job-skills" open>
      <summary>Job skills · ${match.present.length} of ${terms.length} found in your résumé</summary>
      ${match.present.length ? `<p><strong>In both</strong> · ${esc(match.present.join(", "))}</p>` : ""}
      ${match.missing.length ? `<p><strong>Other skills listed</strong> · ${esc(match.missing.join(", "))}</p>` : ""}
    </details>` : ""}
    <div id="profile">
      <div class="row actions">
        <button class="primary" id="create-draft">${icon("file")} <span>Create draft</span></button>
        ${file !== resume ? '<button class="secondary" id="match-jobs">Match jobs with this résumé</button>' : ""}
      </div>
      <div class="resume-preview" aria-label="Résumé details" role="region">${sections.join("")}</div>
    </div>
    <section id="draft" hidden>
      <label for="edit">Your editable draft</label>
      <textarea id="edit" rows="12" autocomplete="off" spellcheck="false" aria-describedby="export-hint"></textarea>
      <p id="export-hint" role="status"></p>
      <div class="row actions"><button class="primary" id="download">${icon("download")} Download TXT</button>
      <button class="secondary" id="print">Print / Save PDF</button>
      <button class="text" id="back">View résumé</button></div>
    </section>`
    const profile = $("#profile")
    const draft = $("#draft")
    const edit = $<HTMLTextAreaElement>("#edit")
    const create = $("#create-draft")
    const skills = $<HTMLDetailsElement>("#job-skills")
    const download = $<HTMLButtonElement>("#download")
    const print = $<HTMLButtonElement>("#print")
    const hint = $("#export-hint")
    let original: string | undefined
    hasEdits = () => original !== undefined && edit.value !== original
    if (file !== resume) $("#match-jobs").onclick = () => beforeDiscard(() => {
      dialog.close()
      matchJobs(file)
    })
    $("#replace-file").onclick = () => fileInput.click()
    edit.oninput = () => {
      download.disabled = print.disabled = !edit.value.trim()
      hint.textContent = download.disabled ? "Add text to your draft to download or print it." : ""
    }
    create.onclick = () => {
      if (original === undefined) {
        edit.value = draftResume(text, job.title, match)
        original = edit.value
        create.querySelector("span")!.textContent = "Resume editing"
      }
      if (skills) skills.open = false
      profile.hidden = true
      draft.hidden = false
      dialog.scrollTop = 0
      edit.focus({ preventScroll: true })
    }
    $("#back").onclick = () => {
      draft.hidden = true
      profile.hidden = false
      if (skills) skills.open = true
      create.focus()
    }
    download.onclick = () => {
      const url = URL.createObjectURL(new Blob([edit.value], { type: "text/plain;charset=utf-8" }))
      const link = document.createElement("a")
      link.href = url
      link.download = "Resume-" + job.company.replace(/[^\w.-]+/g, "-") + ".txt"
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
    print.onclick = () => {
      const page = document.createElement("div")
      page.id = "printout"
      page.textContent = edit.value
      document.body.append(page)
      window.print()
      page.remove()
    }
    review.hidden = false
    picker.hidden = true
    dialog.scrollTop = 0
    create.focus({ preventScroll: true })
  }

  async function load(file: File) {
    reading?.abort()
    reading = new AbortController()
    const { signal } = reading
    status.textContent = "Reading your résumé…"
    try {
      const text = await readResume(file, signal)
      if (signal.aborted || !dialog.open) return
      status.textContent = ""
      beforeDiscard(() => show({ text, name: file.name }))
    } catch (error) {
      if (!signal.aborted) status.textContent = (error instanceof Error ? error.message : "Try another file.")
        + (review.hidden ? "" : " Your current résumé is unchanged.")
    }
  }

  picker.onclick = () => fileInput.click()
  fileInput.onchange = () => {
    const file = fileInput.files?.[0]
    fileInput.value = ""
    if (file) void load(file)
  }
  picker.ondragover = (e) => {
    e.preventDefault()
    picker.classList.add("dragging")
  }
  picker.ondragleave = () => picker.classList.remove("dragging")
  picker.ondrop = (e) => {
    e.preventDefault()
    picker.classList.remove("dragging")
    const file = e.dataTransfer?.files[0]
    if (file) void load(file)
  }
  dialog.showModal()
  if (resume) show(resume)
  else picker.focus()
}
