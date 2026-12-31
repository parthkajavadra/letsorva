import { api } from "../api.js";
import { badge, date, draw, el, money, pager, start } from "../ui.js";

async function load(page) {
  const data = await api("GET", `/orders/?page=${page}`);
  draw(
    el("h1", {}, "Your orders"),
    data.count === 0 ? el("p", {}, "You haven't ordered anything yet. ", el("a", { href: "/shop/" }, "Browse products"))
      : el("ul", { class: "lines" }, data.results.map((order) => el("li", {},
        el("div", { class: "grow" },
          el("a", { href: `/orders/${order.number}/` }, order.number),
          el("div", { class: "muted" }, `${date(order.created_at)} · ${order.items.map((i) => i.product_name).join(", ")}`)),
        badge(order),
        el("strong", {}, money(order.total))))),
    pager(data, (next) => start(() => load(next))));
}
start(() => load(1));
