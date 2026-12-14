import { getDocument, GlobalWorkerOptions } from "pdfjs-dist"
import worker from "pdfjs-dist/build/pdf.worker.min.mjs?url"

GlobalWorkerOptions.workerSrc = worker

export async function pdfText(bytes: Uint8Array, signal: AbortSignal): Promise<string> {
  signal.throwIfAborted()
  const task = getDocument({ data: bytes, disableFontFace: true, useWasm: false })
  const cancel = () => void task.destroy()
  signal.addEventListener("abort", cancel, { once: true })
  try {
    const pdf = await task.promise
    const pages: string[] = []
    for (let n = 1; n <= pdf.numPages; n++) {
      signal.throwIfAborted()
      const page = await pdf.getPage(n)
      const content = await page.getTextContent()
      let text = "", end = 0, baseline = 0
      // PDF glyph runs can split a word or contain a whole line.
      for (const part of content.items) {
        if (!("str" in part)) continue
        const [, , , , x, y] = part.transform
        if (text && !text.endsWith("\n") && part.str) {
          if (Math.abs(y - baseline) > part.height * 0.6) text += "\n"
          else if (x - end > part.height * 0.15 && !/\s$/.test(text)) text += " "
        }
        text += part.str + (part.hasEOL ? "\n" : "")
        end = x + part.width
        baseline = y
      }
      pages.push(text.trim())
      page.cleanup()
    }
    return pages.join("\n\n")
  } finally {
    signal.removeEventListener("abort", cancel)
    if (!signal.aborted) await task.destroy()
  }
}
