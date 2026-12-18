"use strict";

// Draws pattern results. Shared by the search and history pages.

const PAGE = 24;

let matches = [];
let shown = 0;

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

  const title = m.url
    ? el("a", { href: m.url, target: "_blank", rel: "noopener", textContent: m.name })
    : m.name;
  const craft = m.craft === "crochet" ? "Crochet" : "Knitting";
  const rating = m.rating ? `rated ${m.rating} of 5 (${number(m.rating_count)})` : "not rated yet";
  return el("article", { className: "card" },
    photo,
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

function clearResults() {
  matches = [];
  shown = 0;
  $("summary").hidden = true;
  $("cards").replaceChildren();
  $("more").hidden = true;
}

function showResults(data) {
  matches = data.matches;
  const n = matches.length;
  $("summary-title").textContent = n
    ? `${number(n)} ${n === 1 ? "pattern" : "patterns"} for your yarn, best match first`
    : "No patterns matched";
  const detail = [
    `You have about ${number(data.yards)} yards of ${data.weight} yarn${data.estimated ? " (estimated from its weight)" : ""}.`,
    `Checked ${number(data.checked)} patterns on Ravelry.`,
  ];
  if (data.skipped_unknown_yardage) detail.push(`${number(data.skipped_unknown_yardage)} left out because their yardage isn't listed.`);
  if (data.skipped_unknown_fiber) detail.push(`${number(data.skipped_unknown_fiber)} left out because their fiber isn't listed.`);
  if (data.saved === false) detail.push("This search couldn't be saved to your history.");
  if (!n) detail.push("Try both crafts, fewer fiber limits, an apparel age group, or including paid patterns.");
  $("summary-detail").textContent = detail.join(" ");
  $("summary").hidden = false;
  showMore();
}

$("more").addEventListener("click", showMore);
