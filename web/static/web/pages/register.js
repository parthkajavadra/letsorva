import { api } from "../api.js";
import { draw, el, field, run, showFieldErrors, toast } from "../ui.js";

const sellersWelcome = "multipleSellers" in document.body.dataset;
const button = el("button", { class: "button" }, "Create account");
const form = el("form", { class: "form" },
  el("h1", {}, "Create account"),
  field("Name", "name", { autocomplete: "name", maxlength: 120 }),
  field("Email", "email", { type: "email", autocomplete: "username" }),
  field("Password", "password", { type: "password", autocomplete: "new-password", minlength: 8 }),
  sellersWelcome && el("label", { class: "field" }, "I want to",
    el("select", { name: "role" }, el("option", { value: "customer" }, "Shop"), el("option", { value: "seller", selected: new URLSearchParams(location.search).get("role") === "seller" }, "Shop and sell"))),
  button,
  el("p", {}, "Already have an account? ", el("a", { href: "/login/" + location.search }, "Sign in")));

form.addEventListener("submit", (event) => {
  event.preventDefault();
  run(button, async () => {
    showFieldErrors(form, null);
    try {
      await api("POST", "/auth/register/", Object.fromEntries(new FormData(form)));
    } catch (error) {
      return showFieldErrors(form, error);
    }
    toast("Account created. Sign in to continue.");
    setTimeout(() => (location.href = "/login/" + location.search), 1200);
  });
});
draw(form);
