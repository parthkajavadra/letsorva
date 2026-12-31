import { api } from "../api.js";
import { app, draw, el, field, money, run, showFieldErrors, start, totals } from "../ui.js";

// One key per visit to this page. If the reply gets lost and the customer
// presses the button again, the server sees the same key and returns the first order, not a second one.
const idempotencyKey = crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");

start(async () => {
  const [cart, previous] = await Promise.all([api("GET", "/cart/"), api("GET", "/orders/?page_size=1")]);
  if (!cart.items.length) return location.replace("/cart/");

  const last = previous.results[0]; // start with the address from the latest order
  const button = el("button", { class: "button" }, "Continue to payment");
  const stateField = field("State", "state", { tag: "select", autocomplete: "address-level1" });
  stateField.querySelector("select").append(el("option", { value: "" }, "Choose"),
    ...app.dataset.states.split("|").map((name) => el("option", { value: name, selected: name === last?.state }, name)));
  const form = el("form", { class: "form" },
    el("h2", {}, "Delivery address"),
    field("Full name", "full_name", { value: last?.full_name, autocomplete: "name", maxlength: 120 }),
    field("Phone", "phone", { value: last?.phone, type: "tel", autocomplete: "tel" }),
    field("Address", "address", { value: last?.address, autocomplete: "street-address", maxlength: 255 }),
    el("div", { class: "pair" },
      field("City", "city", { value: last?.city, autocomplete: "address-level2", maxlength: 80 }),
      stateField),
    field("PIN code", "pincode", { value: last?.pincode, inputmode: "numeric", autocomplete: "postal-code", maxlength: 6 }),
    button,
    el("p", { class: "muted" }, "You can still cancel before the order ships."));

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    run(button, async () => {
      showFieldErrors(form, null);
      const details = { ...Object.fromEntries(new FormData(form)), expected_total: cart.total };
      try {
        const order = await api("POST", "/orders/", details, { "Idempotency-Key": idempotencyKey });
        location.href = `/orders/${order.number}/`;
      } catch (error) {
        showFieldErrors(form, error);
      }
    });
  });

  draw(el("h1", {}, "Checkout"), el("div", { class: "split" }, form,
    el("aside", { class: "panel" }, el("h2", {}, "Your order"),
      el("ul", { class: "summary" }, cart.items.map((item) =>
        el("li", {}, el("span", {}, `${item.quantity} × ${item.product.name}`), el("span", {}, money(item.line_total))))),
      totals(cart))));
});
