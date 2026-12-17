"use strict";

const form = document.getElementById("login");
const problem = document.getElementById("problem");
const button = document.getElementById("go");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  problem.textContent = "";
  button.disabled = true;
  try {
    const response = await fetch("api/login", {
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
