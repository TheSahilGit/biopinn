// Copy the BibTeX entry (works also on plain http, where the clipboard API is not available).
document.getElementById("copy-bibtex").addEventListener("click", async () => {
  const text = document.getElementById("bibtex-text").textContent, done = document.getElementById("copy-done");
  try {
    await navigator.clipboard.writeText(text);
  } catch (e) {
    const range = document.createRange();
    range.selectNodeContents(document.getElementById("bibtex-text"));
    const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
    if (!document.execCommand("copy")) { done.textContent = "Selected: press Ctrl+C to copy."; return; }
    sel.removeAllRanges();
  }
  done.textContent = "Copied.";
});
