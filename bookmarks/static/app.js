"use strict";

const get = (id) => document.getElementById(id);
const form = get("search-form");
const query = get("query");
const folders = get("folders");
const results = get("results");
const file = get("file");
let folderLabels = new Map();
let state = { folder: null, query: null, mode: "and", page: 1 };
let requestNumber = 0;
let writing = false;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function api(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("The local server could not be reached. Check that it is running and retry.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

function notice(message = "", isError = false) {
  const node = get("notice");
  node.hidden = !message;
  node.classList.toggle("error", isError);
  node.textContent = message;
}

function folderName(folder) {
  return folder.length ? folder.join(" / ") : "Unfiled";
}

function drawFolders(library) {
  const items = [{ id: null, path: [], count: library.count }, ...library.folders];
  folderLabels = new Map();
  folders.replaceChildren(...items.map(({ id, path, count }) => {
    const label = id === null ? "All bookmarks" : folderName(path);
    folderLabels.set(id, label);
    const button = element("button");
    button.type = "button";
    button.dataset.folder = JSON.stringify(id);
    button.setAttribute("aria-current", String(id === state.folder));
    const icon = element("span", "folder-mark");
    icon.setAttribute("aria-hidden", "true");
    button.append(icon, element("span", "folder-label", label), element("span", "folder-count", count));
    button.addEventListener("click", () => refresh({ ...state, folder: id, page: 1 }));
    return button;
  }));
}

function card(record) {
  const node = element("article", "card");
  const top = element("div", "card-head");
  let urlObject;
  try {
    urlObject = new URL(record.url);
  } catch {
    // Browser URL validation can be stricter than the import parser.
  }
  const host = urlObject?.hostname ?? "?";
  const tile = element("span", "tile", host.slice(0, 1).toUpperCase());
  tile.setAttribute("aria-hidden", "true");
  const content = element("div", "card-content");
  const heading = element("h3");
  if (urlObject && ["http:", "https:"].includes(urlObject.protocol)) {
    const link = element("a", "", record.title);
    link.href = record.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const external = element("span", "external", "↗");
    external.setAttribute("aria-hidden", "true");
    link.append(external, element("span", "sr-only", " (opens in a new tab)"));
    heading.append(link);
  } else {
    heading.textContent = record.title;
  }
  const url = element("p", "card-url", record.url);
  url.title = record.url;
  content.append(heading, url);
  top.append(tile, content);
  const metadata = element("div", "card-meta");
  metadata.append(element("span", "folder-pill", folderName(record.folder)));
  node.append(top, metadata);
  if (record.score) {
    const details = element("details");
    details.append(
      element("summary", "", `Match score ${record.score}`),
      element("p", "", Object.entries(record.matches).map(([term, count]) => `${term} × ${count}`).join(" · "))
    );
    node.append(details);
  }
  return node;
}

function drawResults(data) {
  for (const button of folders.querySelectorAll("button")) {
    const selected = button.dataset.folder === JSON.stringify(state.folder);
    button.setAttribute("aria-current", String(selected));
  }
  get("results-title").textContent = state.query !== null
    ? "Search results"
    : state.folder === null ? "All bookmarks" : folderLabels.get(state.folder);
  const count = `${data.total} ${data.total === 1 ? "bookmark" : "bookmarks"}`;
  const scope = state.folder === null ? "" : ` in ${folderLabels.get(state.folder)}`;
  get("summary").textContent = state.query === null
    ? count : `${count}${scope} matching ${data.terms.join(state.mode === "and" ? " AND " : " OR ")}`;
  get("clear").hidden = state.query === null;
  get("pagination").hidden = data.pages <= 1;
  get("page").textContent = `Page ${data.page} of ${data.pages}`;
  get("previous").disabled = data.page <= 1;
  get("next").disabled = data.page >= data.pages;
  if (data.total) {
    results.replaceChildren(...data.results.map(card));
  } else {
    const empty = element("div", "empty");
    empty.append(
      element("h3", "", state.query === null ? "No bookmarks here yet" : "No matches found"),
      element("p", "", state.query === null
        ? "Import a browser bookmark export or load the sample library."
        : "Check the spelling, try fewer terms, or search all bookmarks.")
    );
    results.replaceChildren(empty);
  }
}

async function refresh(nextState, { loadLibrary = false, keepNotice = false } = {}) {
  const request = ++requestNumber;
  const params = new URLSearchParams({ mode: nextState.mode, page: nextState.page });
  if (nextState.query !== null) params.set("q", nextState.query);
  if (nextState.folder !== null) params.set("folder", nextState.folder);
  if (!keepNotice) notice();
  results.setAttribute("aria-busy", "true");
  try {
    const [data, library] = await Promise.all([
      api(`/api/search?${params}`),
      loadLibrary ? api("/api/library") : null
    ]);
    if (library) drawFolders(library);
    if (request !== requestNumber) return;
    state = nextState;
    drawResults(data);
  } catch (error) {
    if (request === requestNumber) {
      notice(error.message, true);
      if (!results.firstChild) get("summary").textContent = "Library unavailable";
    }
  } finally {
    if (request === requestNumber) results.removeAttribute("aria-busy");
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const mode = new FormData(form).get("mode");
  refresh({ ...state, query: query.value, mode, page: 1 });
});
get("clear").addEventListener("click", () => {
  query.value = "";
  query.focus();
  refresh({ ...state, query: null, page: 1 });
});
get("previous").addEventListener("click", () => refresh({ ...state, page: state.page - 1 }));
get("next").addEventListener("click", () => refresh({ ...state, page: state.page + 1 }));

async function changeLibrary(action, body) {
  if (writing) return;
  writing = true;
  const buttons = ["import", "sample", "rebuild"].map(get);
  buttons.forEach((button) => { button.disabled = true; });
  notice(action === "rebuild" ? "Rebuilding index…" : "Reading bookmarks…");
  try {
    const data = await api(`/api/${action}`, {
      method: "POST", headers: { "X-Bookmark-Client": "local" }, body
    });
    if (action === "rebuild") {
      notice(`Index rebuilt from ${data.count} saved bookmarks.`);
    } else {
      const skipped = data.skipped ? ` Skipped ${data.skipped} invalid or unsupported entries.` : "";
      notice(`Added ${data.added} bookmarks. Ignored ${data.duplicates} duplicates.${skipped}`);
    }
    const next = action === "rebuild" ? { ...state, folder: null } : { ...state, folder: null, query: null };
    if (action !== "rebuild") query.value = "";
    await refresh({ ...next, page: 1 }, { loadLibrary: true, keepNotice: true });
  } catch (error) {
    notice(error.message, true);
  } finally {
    writing = false;
    buttons.forEach((button) => { button.disabled = false; });
  }
}

get("import").addEventListener("click", () => file.click());
file.addEventListener("change", () => {
  const picked = file.files[0];
  file.value = "";
  if (picked?.size > 8 * 1024 * 1024) {
    notice("Choose an HTML export no larger than 8 MiB.", true);
  } else if (picked) {
    changeLibrary("import", picked);
  }
});
get("sample").addEventListener("click", () => changeLibrary("sample"));
get("rebuild").addEventListener("click", () => changeLibrary("rebuild"));
refresh(state, { loadLibrary: true });
