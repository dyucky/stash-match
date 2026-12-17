"use strict";

// Runs both the sign-in page and the create-account page.

const form = document.getElementById("login");
const problem = document.getElementById("problem");
const button = document.getElementById("go");
const creating = Boolean(form.again);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  problem.textContent = "";
  if (creating && form.password.value !== form.again.value) {
    problem.textContent = "Those passwords don't match.";
    form.again.focus();
    return;
  }
  button.disabled = true;
  try {
    const response = await fetch(form.dataset.url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: form.username.value, password: form.password.value }),
    });
    if (response.ok) {
      location.href = "./";
      return;
    }
    const data = await response.json().catch(() => ({}));
    problem.textContent = data.detail || "Something went wrong. Try again.";
  } catch {
    problem.textContent = "Couldn't reach Stash Match. Check that it's running.";
  }
  button.disabled = false;
});

// Only the first account can be created here, so show whichever page applies.
async function checkSignup() {
  const response = await fetch("api/signup");
  if (!response.ok) return;
  const { open } = await response.json();
  if (!creating) {
    document.getElementById("signup").hidden = !open;
  } else if (!open) {
    document.getElementById("fields").hidden = true;
    button.hidden = true;
    problem.textContent = "This site already has an account, so no more can be created here.";
  }
}

checkSignup().catch(() => {}); // submitting still explains any problem
