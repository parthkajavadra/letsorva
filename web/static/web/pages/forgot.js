import { api } from "../api.js";
import { draw, el, field, run } from "../ui.js";

const button = el("button", { class: "button" }, "Email me a link");
const form = el("form", { class: "form" },
  el("h1", {}, "Reset your password"),
  el("p", {}, "Enter your email and we'll send a link to choose a new password."),
  field("Email", "email", { type: "email", autocomplete: "username" }),
  button);

form.addEventListener("submit", (event) => {
  event.preventDefault();
  run(button, async () => {
    await api("POST", "/auth/password-reset/", { email: form.elements.email.value });
    draw(el("h1", {}, "Check your email"),
      el("p", {}, `If ${form.elements.email.value} has an account, a link is on its way. It works for one hour.`),
      el("a", { href: "/login/" }, "Back to sign in"));
  });
});
draw(form);
