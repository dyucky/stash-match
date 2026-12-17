"use strict";

let yarnSearch = 0; // ignores replies to searches that are no longer current
let timer;

const chosenFibers = () => [...document.querySelectorAll("#fibers :checked")].map((i) => i.value);

function updateForm() {
  const unknown = $("no-brand").checked;
  $("known").hidden = unknown;
  $("unknown").hidden = !unknown;
  $("per-skein").hidden = !(unknown && $("unit").value === "skeins");
  $("estimate-note").hidden = !(unknown && $("unit").value === "grams");
}

function yarnRow(yarn, keepId) {
  const facts = [yarn.weight || "Weight not listed"];
  if (yarn.yards) facts.push(`${number(yarn.yards)} yd${yarn.grams ? ` / ${number(yarn.grams)} g` : ""}`);
  if (yarn.fibers.length) facts.push(yarn.fibers.join(", "));
  const radio = el("input", { type: "radio", name: "yarn", value: yarn.id, checked: String(yarn.id) === keepId });
  return el("label", {}, radio, el("span", {}, `${yarn.brand} ${yarn.name}`.trim(), el("small", { textContent: facts.join(", ") })));
}

async function searchYarns() {
  const id = ++yarnSearch;
  const q = $("brand").value.trim();
  const keepId = document.querySelector("#yarns :checked")?.value;
  if (q.length < 2) {
    $("yarns").replaceChildren();
    $("yarn-status").textContent = "Type a brand, then pick your yarn from the list.";
    return;
  }
  $("yarn-status").textContent = "Searching yarns…";
  const params = new URLSearchParams({ q });
  chosenFibers().forEach((f) => params.append("fiber", f));
  try {
    const { yarns } = await getJson(`api/yarns?${params}`);
    if (id !== yarnSearch) return;
    $("yarns").replaceChildren(...yarns.map((y) => yarnRow(y, keepId)));
    $("yarn-status").textContent = yarns.length
      ? "Pick your yarn. Add its name to the search if it isn't listed."
      : "No yarns found. Check the spelling, or tick the box below.";
  } catch (error) {
    if (id !== yarnSearch) return;
    $("yarns").replaceChildren();
    $("yarn-status").textContent = error.message;
  }
}

async function findPatterns(event) {
  event.preventDefault();
  const unknown = $("no-brand").checked;
  const yarn = document.querySelector("#yarns :checked");

  clearResults();
  if (!unknown && !yarn) return showMessage("Pick a yarn first, or tick “I don't know the brand”.");
  if (!(Number($("amount").value) > 0)) return showMessage("Enter an amount greater than zero.");

  const params = new URLSearchParams({
    amount: $("amount").value,
    unit: $("unit").value,
    craft: document.querySelector("[name=craft]:checked").value,
    free_only: $("free").checked,
  });
  params.set(unknown ? "weight" : "yarn_id", unknown ? $("weight").value : yarn.value);
  if (!$("per-skein").hidden && $("yards-per-skein").value) params.set("yards_per_skein", $("yards-per-skein").value);
  chosenFibers().forEach((f) => params.append("fiber", f));

  $("go").disabled = true;
  showMessage("Looking through Ravelry's patterns. This can take several seconds…");
  try {
    const data = await getJson(`api/patterns?${params}`);
    showMessage("");
    showResults(data);
  } catch (error) {
    showMessage(error.message);
  } finally {
    $("go").disabled = false;
  }
}

async function start() {
  $("form").addEventListener("submit", findPatterns);
  $("no-brand").addEventListener("change", updateForm);
  $("unit").addEventListener("change", updateForm);
  $("fibers").addEventListener("change", searchYarns);
  $("brand").addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(searchYarns, 400);
  });
  updateForm();
  try {
    const { weights, fibers } = await getJson("api/options");
    $("weight").append(...weights.map((w) => new Option(`${w.name}: ${w.hint}`, w.value)));
    $("weight").value = "worsted";
    $("fibers").append(...fibers.map((f) =>
      el("label", {}, el("input", { type: "checkbox", value: f }), el("span", { textContent: f[0].toUpperCase() + f.slice(1) }))));
  } catch (error) {
    showMessage(error.message);
  }
}

start();
