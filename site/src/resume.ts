export const fileLimit = 5 * 1024 * 1024
export type ResumeFile = { name: string; text: string }

export function resumeSections(text: string) {
  const heading = /^(?:(?:professional|career|personal|technical|core|relevant|work|employment|selected|academic|key) )?(?:profile|summary|objective|experience|history|skills|skills & tools|education|qualifications|projects|certifications?|achievements|awards|languages|publications|interests|training|internships|contact(?: details)?|about me)$/i
  const sections = [{ title: "", lines: [] as string[] }]
  for (const line of text.split("\n")) {
    const [label, ...rest] = line.trim().split(/\s*:/)
    if (heading.test(label)) {
      const content = rest.join(":").trim()
      sections.push({ title: label, lines: content ? [content] : [] })
    } else sections[sections.length - 1].lines.push(line)
  }
  return sections.filter((s) => s.title || s.lines.join("").trim())
}

export async function readResume(file: File, signal: AbortSignal): Promise<string> {
  const ext = file.name.split(".").pop()?.toLowerCase()
  if (!["pdf", "docx", "txt"].includes(ext || "")) throw new Error("Choose a PDF, DOCX or TXT file.")
  if (file.size > fileLimit) throw new Error("Choose a résumé smaller than 5 MB.")
  if (!file.size) throw new Error("This file is empty. Choose another résumé.")
  let raw: string
  try {
    if (ext === "txt") raw = await file.text()
    else {
      const bytes = new Uint8Array(await file.arrayBuffer())
      signal.throwIfAborted()
      raw = ext === "pdf"
        ? await (await import("./resume-pdf")).pdfText(bytes, signal)
        : await (await import("./resume-docx")).docxText(bytes)
    }
  } catch (error) {
    if (error instanceof Error && error.name === "PasswordException")
      throw new Error("This PDF needs a password. Choose an unlocked copy.")
    throw new Error("We couldn’t read that file. Try exporting your résumé as PDF, DOCX or TXT.")
  }
  signal.throwIfAborted()
  const text = raw.replace(/\r\n?/g, "\n").replace(/\n{3,}/g, "\n\n").trim()
  if (!text || text.includes("\0"))
    throw new Error("No readable text found. For a scanned résumé, use a copy with selectable text.")
  if (text.length > 40_000) throw new Error("Choose a shorter résumé with up to 40,000 characters.")
  return text
}
