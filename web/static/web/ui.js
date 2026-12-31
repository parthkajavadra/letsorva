// Small helpers for drawing pages.

export const app = document.getElementById("app");
export const signedIn = Boolean(app.dataset.signedIn);

// el("a", {href: "/"}, "Home") creates <a href="/">Home</a>.
// Text is always added as text, never as HTML, so a product named "<script>" is harmless.
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name === "value") node.value = value;
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

export function draw(...children) {
  app.replaceChildren(...children.flat().filter(Boolean));
}

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", trailingZeroDisplay: "stripIfInteger" });
export const money = (amount) => rupees.format(amount);
export const date = (iso) => new Date(iso).toLocaleDateString("en-IN", { dateStyle: "medium" });

let toastTimer;
export function toast(message, isError = false) {
  const box = document.getElementById("toast");
  box.textContent = message;
  box.className = isError ? "show error" : "show";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (box.className = ""), 5000);
}

export function setCartCount(count) {
  const badge = document.getElementById("cart-count");
  if (!badge) return;
  badge.textContent = count;
  badge.hidden = count === 0;
}

export function goToLogin() {
  location.href = "/login/?next=" + encodeURIComponent(location.pathname + location.search);
}

// Runs an action for a button: blocks double clicks and shows any error.
export async function run(button, action) {
  button.disabled = true;
  document.getElementById("toast").className = ""; // clear the previous message
  try {
    return await action();
  } catch (error) {
    if (error.status === 401) return goToLogin();
    toast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

// Draws a page, or a message if its data can't be loaded.
export async function start(loadPage) {
  try {
    await loadPage();
  } catch (error) {
    if (error.status === 401) return goToLogin();
    draw(
      el("h1", {}, error.status === 404 ? "Page not found" : "This page couldn't load"),
      el("p", {}, error.status === 404 ? "It may have been removed." : error.message),
      el("a", { href: "/shop/", class: "button" }, "Go to the shop"),
    );
    if (!error.status) console.error(error);
  }
}

export function picture(product) {
  if (product.image) return el("img", { class: "picture", src: product.image, alt: product.name, loading: "lazy" });
  return el("div", { class: "picture", "aria-hidden": "true" }, product.name.charAt(0));
}

export function card(product) {
  return el("a", { class: "card", href: `/products/${product.slug}/` },
    picture(product),
    el("span", { class: "card-name" }, product.name),
    el("span", { class: "price" }, money(product.price)),
    product.stock === 0 ? el("span", { class: "muted" }, "Sold out")
      : product.stock <= 5 ? el("span", { class: "low" }, `Only ${product.stock} left`) : null);
}

// The lines between the items and the total, for the cart, checkout and order pages.
export function totals(data) {
  return [
    el("ul", { class: "summary" },
      el("li", {}, el("span", {}, "Items"), el("span", {}, money(data.subtotal))),
      el("li", {}, el("span", {}, "Delivery"), el("span", {}, Number(data.shipping) ? money(data.shipping) : "Free"))),
    el("div", { class: "total" }, el("span", {}, "Total"), el("strong", {}, money(data.total))),
  ];
}

export const badge = (order) => el("span", { class: `badge ${order.status}` }, order.status_label);

export function field(label, name, props = {}) {
  const { tag = "input", ...rest } = props;
  return el("label", { class: "field" }, label, el(tag, { name, required: true, ...rest }), el("span", { class: "field-error", "data-for": name }));
}

// Puts each error from the API under the field it belongs to.
export function showFieldErrors(form, error) {
  let shown = false;
  for (const slot of form.querySelectorAll(".field-error")) {
    const messages = error?.fields[slot.dataset.for];
    slot.textContent = messages ? [messages].flat().join(" ") : "";
    shown ||= Boolean(messages);
  }
  if (error && !shown) toast(error.message, true);
}

export function pager(data, onPage) {
  if (data.pages <= 1) return null;
  return el("nav", { class: "pager", "aria-label": "Pages" },
    el("button", { disabled: !data.previous, onclick: () => onPage(data.page - 1) }, "Previous"),
    el("span", {}, `Page ${data.page} of ${data.pages}`),
    el("button", { disabled: !data.next, onclick: () => onPage(data.page + 1) }, "Next"),
  );
}
