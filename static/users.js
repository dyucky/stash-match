"use strict";

const ALERTS = {
  sent: "An email alert was sent to you.",
  not_set_up: "No email alert was sent, because email isn't set up in .env.",
  failed: "The email alert couldn't be sent. The site's log says why.",
};

const when = (iso) => new Date(iso).toLocaleDateString([], { dateStyle: "medium" });

async function showAccounts() {
  const { users } = await getJson("api/users");
  $("accounts").replaceChildren(...users.map((u, i) =>
    el("li", {}, el("strong", { textContent: u.username }),
      el("span", { textContent: [u.email || "no email", i === 0 ? "owner" : "", `since ${when(u.created_at)}`].filter(Boolean).join(", ") }))));
  $("list").hidden = false;
}

async function createAccount(event) {
  event.preventDefault();
  showMessage("");
  if ($("password").value !== $("again").value) {
    showMessage("Those passwords don't match.");
    $("again").focus();
    return;
  }
  $("go").disabled = true;
  try {
    const response = await fetch("api/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: $("username").value, email: $("email").value, password: $("password").value }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      showMessage(data.detail || "Something went wrong. Try again.");
      return;
    }
    $("create").reset();
    showMessage(`Account created for ${data.username} (${data.email}). ${ALERTS[data.alert] || ""}`);
    await showAccounts();
  } catch {
    showMessage("Couldn't reach Stash Match. Check that it's running.");
  } finally {
    $("go").disabled = false;
  }
}

async function start() {
  $("create").addEventListener("submit", createAccount);
  try {
    const { owner } = await getJson("api/me");
    if (!owner) return showMessage("Only the site's owner can create accounts.");
    $("create").hidden = false;
    await showAccounts();
  } catch (error) {
    showMessage(error.message);
  }
}

start();
