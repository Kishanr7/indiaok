try {
  document.documentElement.dataset.theme = localStorage.getItem("theme") || ""
} catch {
  // Storage can be unavailable in private browsing.
}
