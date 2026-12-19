"use strict";

// Draws pattern results. Shared by the search and history pages.

const PAGE = 24;

let found = []; // every result of the search, best match first
let matches = []; // what's shown: removed ones left out, liked ones first
let shown = 0;
let marks = { liked: new Set(), removed: new Set() };

function yardsText(m) {
  return m.yards_max > m.yards_min
    ? `${number(m.yards_min)}–${number(m.yards_max)} yards`
    : `${number(m.yards_min)} yards`;
}

function usageText(m) {
  if (m.projects === undefined) return ""; // saved before usage was tracked
  const count = (n, one, many) => `${number(n)} ${n === 1 ? one : many}`;
  return `${count(m.projects, "project", "projects")}, ${count(m.favorites, "favorite", "favorites")}, in ${count(m.queued, "queue", "queues")}`;
}

function card(m) {
  const photo = el("div", { className: "photo" }, "No photo");
  if (m.photo) photo.append(el("img", { src: m.photo, alt: "", loading: "lazy" }));
  photo.append(el("span", { className: "score", textContent: `${m.score}% match` }));
  const liked = marks.liked.has(m.id);
  const like = el("button", {
    type: "button", className: "mark like", textContent: liked ? "♥ Liked" : "♡ Like",
    title: liked ? "Unlike" : "Like, to list it first",
  });
  like.setAttribute("aria-pressed", String(liked));
  like.setAttribute("aria-label", `Like ${m.name}`);
  like.addEventListener("click", () => setMark(m.id, liked ? null : "liked"));
  const remove = el("button", { type: "button", className: "mark remove", textContent: "Remove", title: "Hide it from your results" });
  remove.setAttribute("aria-label", `Remove ${m.name}`);
  remove.addEventListener("click", () => setMark(m.id, "removed"));

  const title = m.url
    ? el("a", { href: m.url, target: "_blank", rel: "noopener", textContent: m.name })
    : m.name;
  const craft = m.craft === "crochet" ? "Crochet" : "Knitting";
  const rating = m.rating ? `rated ${m.rating} of 5 (${number(m.rating_count)})` : "not rated yet";
  return el("article", { className: liked ? "card liked" : "card" },
    photo,
    el("div", { className: "marks" }, like, remove),
    el("h3", {}, title),
    el("p", { className: "meta", textContent: m.designer ? `by ${m.designer}` : "" }),
    el("p", { textContent: m.reason }),
    el("p", { className: "meta", textContent: `${craft}, ${yardsText(m)}, ${m.free ? "free" : "paid"}${m.available === false ? ", discontinued" : m.print_only ? ", print only" : ""}, ${rating}` }),
    el("p", { className: "meta", textContent: usageText(m) }));
}

function showMore() {
  $("cards").append(...matches.slice(shown, shown + PAGE).map(card));
  shown = Math.min(shown + PAGE, matches.length);
  $("more").hidden = shown >= matches.length;
}

// Liked patterns first, newest like first; the rest stay in best-match order.
function arrange() {
  const kept = found.filter((m) => !marks.removed.has(m.id));
  const likedOrder = [...marks.liked];
  const rank = (m) => (marks.liked.has(m.id) ? likedOrder.indexOf(m.id) : Infinity);
  matches = kept.map((m, i) => [m, i]).sort(([a, i], [b, j]) => rank(a) - rank(b) || i - j).map(([m]) => m);
}

function render(keep = 0) {
  arrange();
  $("cards").replaceChildren();
  shown = 0;
  showMore();
  while (shown < keep && shown < matches.length) showMore();
  showRemovedNote();
}

function showRemovedNote() {
  const hidden = found.filter((m) => marks.removed.has(m.id));
  let note = document.getElementById("removed-note");
  if (!note) {
    note = el("p", { id: "removed-note", className: "meta" });
    $("summary").append(note);
  }
  note.hidden = !hidden.length;
  if (!hidden.length) return;
  const back = el("button", { type: "button", className: "link", textContent: "Bring them back" });
  back.addEventListener("click", async () => {
    for (const m of hidden) await setMark(m.id, null, false);
    render(shown);
  });
  note.replaceChildren(`${number(hidden.length)} removed ${hidden.length === 1 ? "pattern" : "patterns"} hidden. `, back);
}

async function setMark(id, mark, redraw = true) {
  try {
    const response = await fetch(`api/marks/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mark }),
    });
    if (response.status === 401) return void (location.href = "login.html");
    if (!response.ok) throw new Error();
  } catch {
    showMessage("Couldn't save that. Try again.");
    return;
  }
  marks.liked.delete(id);
  marks.removed.delete(id);
  if (mark === "liked") marks.liked = new Set([id, ...marks.liked]);
  if (mark === "removed") marks.removed.add(id);
  if (redraw) render(shown);
}

function clearResults() {
  found = [];
  matches = [];
  shown = 0;
  $("summary").hidden = true;
  $("cards").replaceChildren();
  $("more").hidden = true;
}

async function showResults(data) {
  try {
    const saved = await getJson("api/marks");
    marks = { liked: new Set(saved.liked), removed: new Set(saved.removed) };
  } catch {
    // Show the results anyway, unsorted by likes.
  }
  found = data.matches;
  const n = found.filter((m) => !marks.removed.has(m.id)).length;
  $("summary-title").textContent = n
    ? `${number(n)} ${n === 1 ? "pattern" : "patterns"} for your yarn, best match first`
    : "No patterns matched";
  const detail = [
    `You have about ${number(data.yards)} yards of ${data.weight} yarn${data.estimated ? " (estimated from its weight)" : ""}.`,
    `Checked ${number(data.checked)} patterns on Ravelry.`,
  ];
  if (data.for_yarn) detail.push(`The first ${number(data.for_yarn)} suggest your yarn${marks.liked.size ? ", after any you liked" : ""}.`);
  if (data.skipped_unknown_yardage) detail.push(`${number(data.skipped_unknown_yardage)} left out because their yardage isn't listed.`);
  if (data.skipped_unknown_fiber) detail.push(`${number(data.skipped_unknown_fiber)} left out because their fiber isn't listed.`);
  if (data.saved === false) detail.push("This search couldn't be saved to your history.");
  if (!n) detail.push("Try both crafts, fewer fiber limits, an apparel age group, or including paid patterns.");
  $("summary-detail").textContent = detail.join(" ");
  $("summary").hidden = false;
  render();
}

$("more").addEventListener("click", showMore);
