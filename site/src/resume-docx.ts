import { unzipSync } from "fflate"

function paragraphs(bytes: Uint8Array): string {
  const xml = new TextDecoder().decode(bytes)
  if (/<!DOCTYPE/i.test(xml)) throw new Error("Unexpected document type")
  const doc = new DOMParser().parseFromString(xml, "application/xml")
  if (doc.querySelector("parsererror")) throw new Error("Invalid Word XML")
  const lines: string[] = []
  for (const p of doc.getElementsByTagNameNS("*", "p")) {
    let text = ""
    for (const el of p.getElementsByTagName("*")) {
      if (el.localName === "t") text += el.textContent
      if (el.localName === "tab") text += "\t"
      if (el.localName === "br" || el.localName === "cr") text += "\n"
    }
    if (text.trim()) lines.push((p.getElementsByTagNameNS("*", "numPr").length ? "• " : "") + text.trim())
  }
  return lines.join("\n")
}

export function docxText(bytes: Uint8Array): string {
  // Only read Word text. Ignore embedded files, images, links and styles.
  let remaining = 4 * 1024 * 1024
  const files = unzipSync(bytes, {
    filter(entry) {
      if (!/^word\/(?:document|(?:header|footer)\d+)\.xml$/.test(entry.name)) return false
      remaining -= entry.originalSize
      if (remaining < 0) throw new Error("Oversized document")
      return true
    },
  })
  if (!files["word/document.xml"]) throw new Error("Missing Word document")
  const parts = (prefix: string) =>
    Object.keys(files).filter((name) => name.startsWith("word/" + prefix)).map((name) => paragraphs(files[name]))
  return [...new Set([...parts("header"), ...parts("document"), ...parts("footer")])].filter(Boolean).join("\n")
}
