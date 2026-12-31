import { api } from "../api.js";
import { card, draw, el, pager, start } from "../ui.js";

// The page address holds the filters, so results can be bookmarked and the Back button works.
const params = () => new URLSearchParams(location.search);

function change(updates) {
  const next = params();
  next.delete("page"); // new filters start again at page 1
  for (const [name, value] of Object.entries(updates)) value ? next.set(name, value) : next.delete(name);
  history.pushState(null, "", next.size ? "?" + next : location.pathname);
  start(load);
}

let categories;
let latest = 0;

async function load() {
  const request = ++latest;
  categories ??= await api("GET", "/categories/");
  const query = params();
  const data = await api("GET", "/products/?" + query);
  if (request !== latest) return; // a newer search has started, so ignore this older answer

  const select = (name, label, options) =>
    el("label", { class: "field" }, label,
      el("select", { onchange: (e) => change({ [name]: e.target.value }) },
        options.map(([value, text]) => el("option", { value, selected: value === (query.get(name) ?? "") }, text))));
  const price = (name, label) =>
    el("label", { class: "field" }, label,
      el("input", { type: "number", min: 0, value: query.get(name) ?? "", onchange: (e) => change({ [name]: e.target.value }) }));

  const search = query.get("search");
  const category = categories.find((c) => c.slug === query.get("category"));
  draw(
    el("h1", {}, search ? `Results for “${search}”` : category?.name ?? "All products"),
    el("div", { class: "filters" },
      select("category", "Category", [["", "All categories"], ...categories.map((c) => [c.slug, c.name])]),
      select("ordering", "Sort by", [["", "Newest"], ["price", "Price: low to high"], ["-price", "Price: high to low"], ["name", "Name"]]),
      price("min_price", "Min price (₹)"),
      price("max_price", "Max price (₹)"),
      el("label", { class: "check" },
        el("input", { type: "checkbox", checked: query.get("in_stock") === "true", onchange: (e) => change({ in_stock: e.target.checked && "true" }) }),
        "In stock only"),
    ),
    el("p", { class: "muted" }, `${data.count} ${data.count === 1 ? "product" : "products"}`),
    data.count
      ? el("div", { class: "grid" }, data.results.map(card))
      : el("p", {}, "Nothing matches. Try fewer words or clear a filter. ", el("a", { href: "/shop/" }, "Clear all")),
    pager(data, (page) => { change({ page }); scrollTo(0, 0); }),
  );
}

addEventListener("popstate", () => start(load));
start(load);
