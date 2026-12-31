import { api } from "../api.js";
import { draw, el, field, run, showFieldErrors, start, toast } from "../ui.js";

start(async () => {
  const me = await api("GET", "/auth/me/");
  const save = el("button", { class: "button" }, "Save");
  const form = el("form", { class: "form" },
    field("Name", "name", { value: me.name, maxlength: 120, autocomplete: "name" }),
    field("Email", "email", { value: me.email, disabled: true }),
    save);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    run(save, async () => {
      showFieldErrors(form, null);
      try {
        await api("PATCH", "/auth/me/", { name: form.elements.name.value });
        toast("Saved");
      } catch (error) {
        showFieldErrors(form, error);
      }
    });
  });

  const signOut = el("button", { class: "button quiet", onclick: () => run(signOut, async () => {
    await api("POST", "/auth/logout/");
    location.href = "/";
  }) }, "Sign out");

  draw(el("h1", {}, "Your account"), form,
    el("p", {}, el("a", { href: "/orders/" }, "Your orders")),
    el("p", {}, el("a", { href: "/forgot-password/" }, "Change your password")),
    signOut);
});
