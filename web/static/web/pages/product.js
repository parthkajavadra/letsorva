import { api } from "../api.js";
import { app, card, draw, el, goToLogin, money, picture, run, setCartCount, signedIn, start, toast } from "../ui.js";
import { reviews } from "../reviews.js";

start(async () => {
  const product = await api("GET", `/products/${app.dataset.slug}/`);
  const similar = await api("GET", `/products/?category=${product.category_slug}&in_stock=true&page_size=5`);

  const quantity = el("input", { type: "number", min: 1, max: product.stock, value: 1 });
  const add = el("button", { class: "button", disabled: product.stock === 0, onclick: () => {
    if (!signedIn) return goToLogin();
    if (!quantity.reportValidity()) return;
    run(add, async () => {
      const cart = await api("POST", "/cart/items/", { product: product.id, quantity: Number(quantity.value) });
      setCartCount(cart.count);
      toast("Added to cart");
    });
  } }, product.stock === 0 ? "Sold out" : "Add to cart");

  const others = similar.results.filter((p) => p.id !== product.id).slice(0, 4);
  draw(
    el("div", { class: "product" },
      picture(product),
      el("div", {},
        el("a", { href: `/shop/?category=${product.category_slug}` }, product.category_name),
        el("h1", {}, product.name),
        el("p", { class: "price big" }, money(product.price)),
        el("p", { class: "muted" }, "Price includes taxes."),
        el("p", {}, product.description),
        product.stock > 0 && product.stock <= 5 && el("p", { class: "low" }, `Only ${product.stock} left`),
        product.is_active
          ? el("div", { class: "row" }, product.stock > 0 && el("label", { class: "field small" }, "Quantity", quantity), add)
          : el("p", { class: "notice" }, "Hidden: only you can see this product."),
        el("ul", { class: "facts muted" },
          "multipleSellers" in document.body.dataset && el("li", {}, `Sold by ${product.seller_name}`),
          el("li", {}, el("a", { href: "/delivery/" }, "Delivery costs and tracking")),
          el("li", {}, el("a", { href: "/returns/" }, "Returns and refunds"))))),
    product.is_active && reviews(product.slug),
    others.length > 0 && el("section", {},
      el("h2", {}, `More in ${product.category_name}`), el("div", { class: "grid" }, others.map(card))));
});
