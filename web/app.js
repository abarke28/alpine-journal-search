import { highlightMatches } from "./pdf-highlights.js";

const $ = (selector) => document.querySelector(selector);
const form = $("#search-form");
const query = $("#query");
const journalFilters = $("#journals");
const hits = $("#hits");
const searchStatus = $("#search-status");
const sortRelevance = $("#sort-relevance");
const sortDate = $("#sort-date");
const reader = $("#reader");
const readerTitle = $("#reader-title");
const locationLabel = $("#reader-location");
const openPdf = $("#open-pdf");
const controls = $("#reader-controls");
const paper = $("#paper");
const readerStatus = $("#reader-status");
let sheet = $("#pdf-sheet");
let searchRequest;
let sort = "relevance";
let pdfLibrary;
let loadingTask;
let documentUrl;
let activeHit;
let activeQuery;
let selectedButton;
let pdf;
let pageNumber;
let zoom = 1;
let renderVersion = 0;
let readerVersion = 0;

async function loadJournals() {
  try {
    const response = await fetch("/api/journals");
    if (!response.ok) throw new Error("Journal list unavailable.");
    const { journals } = await response.json();
    const groups = new Map();
    for (const entry of journals) {
      const id = entry.id === "bcmc-newsletter" ? "bcmc" : entry.id;
      if (!groups.has(id)) groups.set(id, []);
      groups.get(id).push(entry.id);
    }
    const publications = new Map([
      ["caj", { shortName: "CAJ", club: "Alpine Club of Canada" }],
      ["bcmc", { shortName: "BCMC", club: "British Columbia Mountaineering Club" }],
      ["voc", { shortName: "VOC", club: "University of British Columbia Varsity Outdoor Club" }],
    ]);
    const order = [...publications.keys(), ...groups.keys()];
    for (const id of new Set(order)) {
      if (!groups.has(id)) continue;
      const name = journals.find((entry) => entry.id === id)?.name ?? id;
      const publication = publications.get(id);
      const label = document.createElement("label");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.name = "journal";
      checkbox.value = groups.get(id).join(",");
      checkbox.defaultChecked = true;
      label.title = publication?.club ?? name;
      checkbox.setAttribute("aria-label", publication ? `${publication.shortName} — ${publication.club}` : name);
      label.append(checkbox, publication?.shortName ?? name);
      journalFilters.append(label);
    }
    journalFilters.hidden = groups.size === 0;
  } catch {
    searchStatus.textContent = "Journal filters are unavailable. You can still search all journals.";
  }
}

loadJournals();

function loadPdfLibrary() {
  const base = "https://cdn.jsdelivr.net/npm/pdfjs-dist@5.4.149";
  pdfLibrary ??= import(`${base}/build/pdf.min.mjs`).then((library) => {
    library.GlobalWorkerOptions.workerSrc = `${base}/build/pdf.worker.min.mjs`;
    return library;
  }).catch((error) => {
    pdfLibrary = undefined;
    throw error;
  });
  return pdfLibrary;
}

function resultItem(hit, term) {
  const item = document.createElement("li");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "hit";
  button.setAttribute("aria-pressed", "false");
  const title = document.createElement("span");
  title.className = "hit-title";
  const page = hit.journal_page ? `Page ${hit.journal_page}` : `PDF page ${hit.pdf_page}`;
  title.textContent = `${page}${hit.page_side ? ` · ${hit.page_side} side` : ""}`;
  const snippet = document.createElement("span");
  snippet.className = "hit-snippet";
  for (const part of hit.snippet.replace(/\s+/g, " ").split(/(\[[^\]]+\])/)) {
    if (part.startsWith("[") && part.endsWith("]")) {
      const highlight = document.createElement("mark");
      highlight.textContent = part.slice(1, -1);
      snippet.append(highlight);
    } else {
      snippet.append(part);
    }
  }
  button.append(title, snippet);
  item.append(button);
  button.addEventListener("click", () => openResult(hit, button, term));
  return item;
}

function renderResults(results, term) {
  const groups = new Map();
  const items = document.createDocumentFragment();
  for (const hit of results) {
    const key = `${hit.journal_id}/${hit.issue}`;
    let pages = groups.get(key);
    if (!pages) {
      const group = document.createElement("li");
      group.className = "issue-group";
      const heading = document.createElement("h3");
      heading.textContent = `${hit.journal} · ${hit.issue_label}`;
      pages = document.createElement("ol");
      group.append(heading, pages);
      items.append(group);
      groups.set(key, pages);
    }
    pages.append(resultItem(hit, term));
  }
  hits.replaceChildren(items);
}

function setSort(next) {
  if (next === sort) return;
  sort = next;
  const byDate = sort !== "relevance";
  sortRelevance.setAttribute("aria-pressed", String(!byDate));
  sortDate.setAttribute("aria-pressed", String(byDate));
  sortDate.textContent = sort === "oldest" ? "Date ↑" : sort === "newest" ? "Date ↓" : "Date";
  sortDate.setAttribute("aria-label", sort === "oldest" ? "Date, oldest first"
    : sort === "newest" ? "Date, newest first" : "Date");
  if (query.value.trim()) form.requestSubmit();
}

sortRelevance.addEventListener("click", () => setSort("relevance"));
sortDate.addEventListener("click", () => setSort(sort === "oldest" ? "newest" : "oldest"));

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const term = query.value.trim();
  if (!term) {
    searchStatus.textContent = "Enter a keyword or phrase.";
    return;
  }
  searchRequest?.abort();
  hits.replaceChildren();
  const journals = new FormData(form).getAll("journal");
  if (!journalFilters.hidden && !journals.length) {
    searchStatus.textContent = "Select at least one journal.";
    return;
  }
  const request = new AbortController();
  searchRequest = request;
  searchStatus.textContent = "Searching…";
  try {
    const params = new URLSearchParams({ q: term, sort });
    for (const id of journals.flatMap((group) => group.split(","))) {
      params.append("journal", id);
    }
    const response = await fetch(`/api/search?${params}`, { signal: request.signal });
    const { results, error } = await response.json();
    if (!response.ok) throw new Error(error || "Search failed.");
    if (request.signal.aborted) return;
    renderResults(results, term);
    searchStatus.textContent = results.length === 50 ? "Showing 50 matching pages."
      : results.length ? `${results.length} matching ${results.length === 1 ? "page" : "pages"}`
      : "No matching pages.";
  } catch (error) {
    if (!request.signal.aborted) searchStatus.textContent = error.message;
  }
});

function updateControls() {
  $("#page-counter").textContent = `PDF page ${pageNumber} of ${pdf.numPages}`;
  $("#previous").disabled = pageNumber === 1;
  $("#next").disabled = pageNumber === pdf.numPages;
  $("#zoom-out").disabled = zoom <= 0.75;
  $("#zoom-in").disabled = zoom >= 3;
  const atHit = pageNumber === activeHit.pdf_page;
  const label = atHit && activeHit.journal_page;
  const inferred = activeHit.journal_page_source === "inferred" ? " (inferred)" : "";
  const side = atHit && activeHit.page_side;
  locationLabel.textContent = label ? `Journal page ${label}${inferred}${side ? ` · ${side} side` : ""}` : "";
  openPdf.href = `${activeHit.pdf_url}#page=${pageNumber}`;
}

async function renderPage({ focusHit = false, resetScroll = false } = {}) {
  const version = ++renderVersion;
  updateControls();
  try {
    const page = await pdf.getPage(pageNumber);
    if (version !== renderVersion) return;
    const viewport = page.getViewport({ scale: 1 });
    const availableWidth = paper.clientWidth - 30;
    const spread = pageNumber === activeHit.pdf_page && activeHit.page_side;
    const scale = Math.min(1.75, Math.max(0.1, availableWidth / viewport.width) * (spread ? 2 : 1)) * zoom;
    const view = page.getViewport({ scale });
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const nextSheet = sheet.cloneNode(true);
    const nextCanvas = nextSheet.querySelector("canvas");
    const textLayer = nextSheet.querySelector(".pdf-text");
    const overlay = nextSheet.querySelector(".pdf-highlights");
    textLayer.replaceChildren();
    overlay.replaceChildren();
    nextCanvas.width = Math.ceil(view.width * ratio);
    nextCanvas.height = Math.ceil(view.height * ratio);
    nextCanvas.style.width = `${view.width}px`;
    nextCanvas.style.height = `${view.height}px`;
    await page.render({
      canvas: nextCanvas, viewport: view,
      transform: ratio === 1 ? null : [ratio, 0, 0, ratio, 0, 0],
    }).promise;
    if (version !== renderVersion) return;
    sheet.replaceWith(nextSheet);
    sheet = nextSheet;
    sheet.hidden = false;
    readerStatus.hidden = true;
    if (resetScroll) paper.scrollTop = 0;
    if (focusHit) paper.scrollLeft = activeHit.page_side === "right" ? paper.scrollWidth : 0;
    try {
      const { TextLayer } = await loadPdfLibrary();
      textLayer.style.setProperty("--total-scale-factor", view.scale * view.userUnit);
      await new TextLayer({ textContentSource: page.streamTextContent(), container: textLayer, viewport: view }).render();
      if (version !== renderVersion) return;
      const firstMatch = highlightMatches(textLayer, overlay, activeQuery, spread || null);
      if (firstMatch && focusHit && pageNumber === activeHit.pdf_page) {
        const match = firstMatch.getBoundingClientRect();
        const readerBounds = paper.getBoundingClientRect();
        if (match.top < readerBounds.top || match.bottom > readerBounds.bottom) {
          paper.scrollTop += match.top - readerBounds.top - paper.clientHeight / 3;
        }
      }
    } catch (error) {
      console.warn("PDF text layer unavailable", error);
    }
  } catch {
    if (version === renderVersion) showReaderError();
  }
}

function showReaderError() {
  controls.hidden = true;
  sheet.hidden = true;
  readerStatus.hidden = false;
  readerStatus.textContent = "The embedded reader couldn’t load this page. Use Open PDF to read it in a new tab.";
}

async function openResult(hit, button, term) {
  const version = ++readerVersion;
  renderVersion++;
  selectedButton?.setAttribute("aria-pressed", "false");
  selectedButton = button;
  button.setAttribute("aria-pressed", "true");
  activeHit = hit;
  activeQuery = term;
  pageNumber = hit.pdf_page;
  zoom = 1;
  readerTitle.textContent = `${hit.journal} · ${hit.issue_label}`;
  locationLabel.textContent = "";
  openPdf.href = `${hit.pdf_url}#page=${pageNumber}`;
  openPdf.hidden = false;
  controls.hidden = true;
  sheet.hidden = true;
  readerStatus.hidden = false;
  readerStatus.textContent = "Loading journal page…";
  if (window.matchMedia("(max-width: 760px)").matches) {
    readerTitle.focus({ preventScroll: true });
    reader.scrollIntoView({ block: "start" });
  }
  try {
    const library = await loadPdfLibrary();
    if (version !== readerVersion) return;
    if (documentUrl !== hit.pdf_url || !loadingTask) {
      loadingTask?.destroy().catch(() => {});
      documentUrl = hit.pdf_url;
      loadingTask = library.getDocument({ url: documentUrl, disableStream: true, disableAutoFetch: true });
    }
    const loaded = await loadingTask.promise;
    if (version !== readerVersion) return;
    pdf = loaded;
    controls.hidden = false;
    await renderPage({ focusHit: true, resetScroll: true });
  } catch {
    if (version === readerVersion) {
      loadingTask?.destroy().catch(() => {});
      loadingTask = undefined;
      showReaderError();
    }
  }
}

function turnPage(delta) {
  const target = pageNumber + delta;
  if (target < 1 || target > pdf.numPages) return;
  pageNumber = target;
  renderPage({ focusHit: true, resetScroll: true });
}

function changeZoom(factor) {
  zoom = Math.max(0.75, Math.min(3, zoom * factor));
  renderPage();
}

$("#previous").addEventListener("click", () => turnPage(-1));
$("#next").addEventListener("click", () => turnPage(1));
$("#zoom-out").addEventListener("click", () => changeZoom(1 / 1.25));
$("#zoom-in").addEventListener("click", () => changeZoom(1.25));
