import { api } from "../api.js";
import { draw, el, field, run, showFieldErrors, toast } from "../ui.js";

// Only follow ?next= to our own site, so a crafted link can't send people elsewhere.
function nextPage() {
  const next = new URL(new URLSearchParams(location.search).get("next") || "/", location.origin);
  return next.origin === location.origin ? next.href : "/";
}

const button = el("button", { class: "button" }, "Sign in");
const form = el("form", { class: "form" },
  el("h1", {}, "Sign in"),
  field("Email", "email", { type: "email", autocomplete: "username" }),
  field("Password", "password", { type: "password", autocomplete: "current-password" }),
  button,
  el("a", { href: "/forgot-password/" }, "Forgot your password?"),
  el("p", {}, "New to Letsorva? ", el("a", { href: "/register/" + location.search }, "Create an account")));

form.addEventListener("submit", (event) => {
  event.preventDefault();
  run(button, async () => {
    showFieldErrors(form, null);
    await api("POST", "/auth/login/", Object.fromEntries(new FormData(form)));
    location.href = nextPage();
  });
});
draw(form);
if (new URLSearchParams(location.search).has("reset")) toast("Password changed. Sign in with the new one.");
