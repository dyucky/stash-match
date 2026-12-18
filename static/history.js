"use strict";

let oldest = null; // id of the last search listed, for loading the next page

function describe(s) {
  const amount = `${s.amount.toLocaleString()} ${s.amount === 1 ? s.unit.replace(/s$/, "") : s.unit}`;
  return `${amount} of ${s.yarn || `${s.weight} yarn, brand unknown`}`;
}

function filters(s) {
  const parts = [s.craft === "both" ? "knitting and crochet" : s.craft];
  if (s.fiber_min) {
    // Since fibers became "all of": each with its least percentage.
    const fibers = s.fibers.map((f, i) => (s.fiber_min[i] ? `${f} ${s.fiber_min[i]}%+` : f));
    if (fibers.length) parts.push(fibers.join(" and "));
  } else if (s.fibers.length) {
    parts.push(s.fibers.join(" or "));
  }
  if (s.include) parts.push(s.include.length ? `${s.include.join(", ")} apparel` : "no apparel");
  if (s.free_only) parts.push("free only");
  if (s.discontinued) parts.push("discontinued too");
  return parts.join(", ");
}

const when = (iso) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

function row(item) {
  const n = item.match_count;
  return el("li", {}, el("a", { href: `history.html?id=${item.id}` },
    el("span", {}, el("strong", { textContent: describe(item.search) }), el("small", { textContent: filters(item.search) })),
    el("span", { className: "when" }, `${number(n)} ${n === 1 ? "pattern" : "patterns"}`, el("small", { textContent: when(item.searched_at) }))));
}

async function loadList() {
  const button = $("older");
  button.disabled = true;
  try {
    const { searches, more } = await getJson(`api/history${oldest ? `?before=${oldest}` : ""}`);
    if (!searches.length && !oldest) {
      showMessage("No searches yet. Each search you run is saved here with its results.");
    }
    $("searches").append(...searches.map(row));
    oldest = searches.at(-1)?.id ?? oldest;
    button.hidden = !more;
  } catch (error) {
    showMessage(error.message);
  } finally {
    button.disabled = false;
  }
}

async function openSearch(id) {
  $("back").hidden = false;
  try {
    const item = await getJson(`api/history/${encodeURIComponent(id)}`);
    $("title").textContent = describe(item.search);
    $("subtitle").textContent = `Searched ${when(item.searched_at)} for ${filters(item.search)}. These are the results saved then.`;
    showResults(item.results);
  } catch (error) {
    showMessage(error.message);
  }
}

$("older").addEventListener("click", loadList);
const opened = new URLSearchParams(location.search).get("id");
if (opened) openSearch(opened);
else loadList();
