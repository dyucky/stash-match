"use strict";

let yarnSearch = 0; // ignores replies to searches that are no longer current
let timer;

const OTHER = "other"; // the "Type another fiber" choice
const fiberName = (n) => ($(`fiber-${n}`).value === OTHER ? $(`custom-${n}`).value.trim() : $(`fiber-${n}`).value);
const capital = (f) => f[0].toUpperCase() + f.slice(1);

// A specific yarn says its own fiber content, so fibers are only chosen without one.
const yarnChosen = () => !$("no-brand").checked && Boolean(document.querySelector("#yarns :checked"));

// The fibers chosen, each with the least percentage wanted (0 for any amount).
function chosenFibers() {
  if (yarnChosen()) return [];
  return [1, 2]
    .map((n) => ({ fiber: fiberName(n), min: Number($(`percent-${n}`).value), typed: $(`fiber-${n}`).value === OTHER }))
    .filter((f) => f.fiber);
}

// Fill both fiber lists, keeping what's chosen. Typed fibers that found patterns come after.
function fillFibers(fibers, saved) {
  for (const n of [1, 2]) {
    const select = $(`fiber-${n}`);
    const keep = fiberName(n).toLowerCase().split(/\s+/).join(" "); // as the server saves it
    const options = [select.options[0], ...fibers.map((f) => new Option(capital(f), f))];
    if (saved.length) {
      const group = el("optgroup", { label: "Added fibers" });
      group.append(...saved.map((f) => new Option(capital(f), f)));
      options.push(group);
    }
    options.push(new Option("Type another fiber…", OTHER));
    select.replaceChildren(...options);
    if ([...select.options].some((o) => o.value === keep && keep !== OTHER)) {
      select.value = keep;
      $(`custom-${n}`).value = "";
    } else if (keep) {
      select.value = OTHER;
    }
  }
  updateFibers();
}

function addFibers(params) {
  const fibers = chosenFibers();
  fibers.forEach((f) => params.append("fiber", f.fiber));
  if (fibers.some((f) => f.min)) fibers.forEach((f) => params.append("fiber_min", f.min));
}

function showPercent(n) {
  const value = Number($(`percent-${n}`).value);
  $(`percent-${n}`).nextElementSibling.textContent = value ? `${value}% of the yarn` : "any amount";
}

function updateFibers(changed) {
  // The two percentages can't add up to more than 100.
  if (changed) {
    const other = changed === 1 ? 2 : 1;
    const room = 100 - Number($(`percent-${changed}`).value);
    if (Number($(`percent-${other}`).value) > room) $(`percent-${other}`).value = room;
  }
  if (!$("fiber-1").value) $("fiber-2").value = "";
  $("fiber-2").closest(".fiber").hidden = !$("fiber-1").value;
  for (const n of [1, 2]) {
    $(`custom-${n}`).hidden = $(`fiber-${n}`).value !== OTHER;
    if (!$(`fiber-${n}`).value) $(`percent-${n}`).value = 0;
    $(`percent-${n}`).closest(".percent").hidden = !$(`fiber-${n}`).value;
    showPercent(n);
  }
}

function updateForm() {
  const unknown = $("no-brand").checked;
  $("known").hidden = unknown;
  $("unknown").hidden = !unknown;
  $("per-skein").hidden = !(unknown && $("unit").value === "skeins");
  $("estimate-note").hidden = !(unknown && $("unit").value === "grams");
  $("fiber-box").hidden = yarnChosen();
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
    updateForm();
    $("yarn-status").textContent = "Type a brand, then pick your yarn from the list.";
    return;
  }
  $("yarn-status").textContent = "Searching yarns…";
  const params = new URLSearchParams({ q });
  addFibers(params);
  try {
    const { yarns } = await getJson(`api/yarns?${params}`);
    if (id !== yarnSearch) return;
    $("yarns").replaceChildren(...yarns.map((y) => yarnRow(y, keepId)));
    updateForm();
    $("yarn-status").textContent = yarns.length
      ? "Pick your yarn. Add its name to the search if it isn't listed."
      : "No yarns found. Check the spelling, or tick the box below.";
  } catch (error) {
    if (id !== yarnSearch) return;
    $("yarns").replaceChildren();
    updateForm();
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
  const fibers = chosenFibers();
  if (!yarnChosen() && [1, 2].some((n) => $(`fiber-${n}`).value === OTHER && !fiberName(n))) return showMessage("Type a fiber name, or choose one from the list.");
  if (fibers.length === 2 && fibers[0].fiber.toLowerCase() === fibers[1].fiber.toLowerCase()) return showMessage("Choose two different fibers.");

  const params = new URLSearchParams({
    amount: $("amount").value,
    unit: $("unit").value,
    craft: document.querySelector("[name=craft]:checked").value,
    free_only: $("free").checked,
    discontinued: $("discontinued").checked,
  });
  params.set(unknown ? "weight" : "yarn_id", unknown ? $("weight").value : yarn.value);
  document.querySelectorAll("[name=include]:checked").forEach((box) => params.append("include", box.value));
  if (!$("per-skein").hidden && $("yards-per-skein").value) params.set("yards_per_skein", $("yards-per-skein").value);
  addFibers(params);

  $("go").disabled = true;
  showMessage("Looking through Ravelry's patterns. This can take several seconds…");
  try {
    const data = await getJson(`api/patterns?${params}`);
    showMessage("");
    showResults(data);
    if (fibers.some((f) => f.typed)) await loadOptions(); // a typed fiber that worked is now listed
  } catch (error) {
    showMessage(error.message);
  } finally {
    $("go").disabled = false;
  }
}

async function start() {
  $("form").addEventListener("submit", findPatterns);
  $("no-brand").addEventListener("change", updateForm);
  $("yarns").addEventListener("change", updateForm);
  $("unit").addEventListener("change", updateForm);
  for (const n of [1, 2]) {
    $(`fiber-${n}`).addEventListener("change", () => {
      updateFibers();
      if ($(`fiber-${n}`).value === OTHER) $(`custom-${n}`).focus();
      else searchYarns();
    });
    $(`custom-${n}`).addEventListener("change", searchYarns);
    $(`percent-${n}`).addEventListener("input", () => updateFibers(n));
    $(`percent-${n}`).addEventListener("change", searchYarns);
  }
  $("brand").addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(searchYarns, 400);
  });
  updateForm();
  try {
    const { weights } = await loadOptions();
    $("weight").append(...weights.map((w) => new Option(`${w.name}: ${w.hint}`, w.value)));
    $("weight").value = "worsted";
  } catch (error) {
    showMessage(error.message);
  }
}

async function loadOptions() {
  const options = await getJson("api/options");
  fillFibers(options.fibers, options.saved_fibers);
  return options;
}

start();
