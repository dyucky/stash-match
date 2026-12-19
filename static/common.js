"use strict";

// Basics every signed-in page uses.

const $ = (id) => document.getElementById(id);
const number = (n) => Math.round(n).toLocaleString();

// Text from Ravelry is only ever set as textContent, never as HTML.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function getJson(url) {
  let response;
  try {
    response = await fetch(url);
  } catch {
    throw new Error("Couldn't reach Stash Match. Check that it's still running.");
  }
  if (response.status === 401) {
    location.href = "login.html";
    throw new Error("Sign in to continue.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || "Something went wrong. Try again.");
  return data;
}

function showMessage(text) {
  $("message").textContent = text;
  $("message").hidden = !text;
}

// Only the owner sees the link to the accounts page.
if ($("users-link").hidden) {
  fetch("api/me")
    .then((response) => (response.ok ? response.json() : {}))
    .then(({ owner }) => { $("users-link").hidden = !owner; })
    .catch(() => {});
}

$("sign-out").addEventListener("click", async () => {
  try {
    await fetch("api/logout", { method: "POST" });
    location.href = "login.html";
  } catch {
    showMessage("Couldn't sign out. Check that Stash Match is running.");
  }
});
