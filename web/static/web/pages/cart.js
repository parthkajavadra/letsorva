import { api } from "../api.js";
import { draw, el, money, picture, run, setCartCount, start, totals } from "../ui.js";

function show(cart) {
  setCartCount(cart.count);
  if (!cart.items.length) {
    return draw(el("h1", {}, "Your cart is empty"), el("a", { class: "button", href: "/shop/" }, "Browse products"));
  }
  const blocked = cart.items.some((item) => item.problem);
  draw(
    el("h1", {}, "Your cart"),
    el("div", { class: "split" },
      el("ul", { class: "lines" }, cart.items.map(line)),
      el("aside", { class: "panel" },
        el("h2", {}, "Summary"),
        totals(cart),
        blocked ? el("p", { class: "low" }, "Fix the marked items to check out.")
          : el("a", { class: "button", href: "/checkout/" }, "Check out"))));
}

function line(item) {
  const quantity = el("input", { type: "number", min: 1, value: item.quantity, "aria-label": `Quantity of ${item.product.name}` });
  quantity.addEventListener("change", async () => {
    if (!quantity.reportValidity()) return;
    const cart = await run(quantity, () => api("PATCH", `/cart/items/${item.id}/`, { quantity: Number(quantity.value) }));
    cart ? show(cart) : (quantity.value = item.quantity); // put the old number back after an error
  });
  const remove = el("button", { class: "link", onclick: async () => {
    const cart = await run(remove, () => api("DELETE", `/cart/items/${item.id}/`));
    if (cart) show(cart);
  } }, "Remove");

  return el("li", {},
    picture(item.product),
    el("div", { class: "grow" },
      el("a", { href: `/products/${item.product.slug}/` }, item.product.name),
      el("div", { class: "muted" }, money(item.product.price), " each"),
      item.problem && el("div", { class: "low" }, item.problem),
      remove),
    quantity,
    el("strong", {}, money(item.line_total)));
}

start(async () => show(await api("GET", "/cart/")));
