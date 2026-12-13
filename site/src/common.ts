import "@fontsource-variable/dm-sans"
import "@fontsource-variable/source-serif-4"
import "@fontsource-variable/source-serif-4/wght-italic.css"
import {
  ArrowUpRight,
  Bookmark,
  BriefcaseBusiness,
  CalendarDays,
  Check,
  ChevronDown,
  CircleCheck,
  Copy,
  Download,
  FilePenLine,
  Globe2,
  Layers,
  Link2,
  Moon,
  Search,
  SlidersHorizontal,
  ArrowDownWideNarrow,
  Sun,
  X,
  createElement,
} from "lucide"
import mark from "./mark.svg"

const paths = {
  open: ArrowUpRight,
  save: Bookmark,
  applied: BriefcaseBusiness,
  calendar: CalendarDays,
  check: Check,
  down: ChevronDown,
  confirmed: CircleCheck,
  copy: Copy,
  download: Download,
  file: FilePenLine,
  globe: Globe2,
  levels: Layers,
  link: Link2,
  moon: Moon,
  search: Search,
  filter: SlidersHorizontal,
  sort: ArrowDownWideNarrow,
  sun: Sun,
  close: X,
}
export type Icon = keyof typeof paths
export const icon = (name: Icon) => {
  const element = createElement(paths[name])
  element.setAttribute("aria-hidden", "true")
  return element.outerHTML
}
export const $ = <T extends HTMLElement = HTMLElement>(selector: string) =>
  document.querySelector<T>(selector)!
export function esc(s: string) {
  return s
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;")
}

export function persist(key: string, value: string): boolean {
  try {
    localStorage.setItem(key, value)
    return true
  } catch {
    return false
  }
}

export function layout() {
  const about = location.pathname.startsWith("/about")
  const tab = about ? "about" : new URLSearchParams(location.search).get("view") || "jobs"
  const current = (view: string) => (view === tab ? 'aria-current="page"' : "")
  $("header").innerHTML = `<div class="wrap masthead">
    <a href="/" class="brand" aria-label="IndiaOK home"><img alt="" width="34" height="34" src="${mark}">India<span>OK</span></a>
    <nav aria-label="Main">
      <a href="/" ${current("jobs")}>Jobs</a>
      <a href="/?view=saved" ${current("saved")}>${icon("save")}Saved</a>
      <a href="/?view=applied" ${current("applied")}>${icon("applied")}Applied</a>
      <a href="/about/" ${current("about")}>About</a>
    </nav>
    <button class="icon theme" id="theme"></button>
  </div>`
  $("footer").innerHTML = `<div class="wrap row">
    <span>IndiaOK · Free and open source</span><div class="row"><a href="/about/">How it works</a>
    <a href="https://github.com/Kishanr7/indiaok">GitHub ${icon("open")}</a></div></div>`
  const root = document.documentElement,
    button = $("#theme")
  const preference = window.matchMedia("(prefers-color-scheme: dark)")
  let choice = root.dataset.theme
  const update = () => {
    const dark = choice === "dark" || (!choice && preference.matches)
    root.dataset.theme = dark ? "dark" : "light"
    root.style.colorScheme = dark ? "dark" : "light"
    button.innerHTML = icon(dark ? "sun" : "moon")
    button.title = "Switch to " + (dark ? "light" : "dark") + " mode"
    button.setAttribute("aria-label", button.title)
  }
  button.onclick = () => {
    choice = root.style.colorScheme === "dark" ? "light" : "dark"
    persist("theme", choice)
    update()
  }
  preference.addEventListener("change", update)
  update()
  document
    .querySelectorAll<HTMLElement>("[data-icon]")
    .forEach((el) => (el.innerHTML = icon(el.dataset.icon as Icon)))
  document.querySelectorAll("select").forEach((el) => el.insertAdjacentHTML("afterend", icon("down")))
}
