import { api } from "../api.js";
import { badge, date, draw, el, field, money, pager, run, showFieldErrors, start, toast } from "../ui.js";

let categories;
let productPage = 1;
let salesPage = 1;

async function load() {
  const [me, cats] = await Promise.all([api("GET", "/auth/me/"), categories ?? api("GET", "/categories/")]);
  categories = cats;
  if (me.role !== "seller") {
    return draw(el("h1", {}, "Seller desk"), el("p", {}, "This page is for seller accounts."));
  }
  if (!me.seller_approved) {
    return draw(el("h1", {}, "Seller desk"), el("p", { class: "notice" },
      "We're reviewing your seller account. You can add products here once it's approved. Until then, you can shop as usual."));
  }
  const [products, sales] = await Promise.all([
    api("GET", `/products/?mine=1&page=${productPage}`),
    api("GET", `/orders/sales/?page=${salesPage}`),
  ]);

  draw(
    el("div", { class: "row between" }, el("h1", {}, "Seller desk"),
      el("button", { class: "button", onclick: () => edit(null) }, "Add product")),
    el("h2", {}, `Products (${products.count})`),
    table(["Product", "Price", "Stock", "Visibility", ""], products.results.map(productRow), "You have no products yet."),
    pager(products, (page) => { productPage = page; start(load); }),
    el("h2", {}, `Sales (${sales.count})`),
    table(["Order", "Item", "Amount", "Status", "Ship to"], sales.results.map((sale) => [
      el("span", {}, sale.order, el("div", { class: "muted" }, date(sale.ordered_at))),
      `${sale.quantity} × ${sale.product_name}`, money(sale.line_total), badge(sale), sale.ship_to,
    ]), "Paid orders for your products appear here."),
    pager(sales, (page) => { salesPage = page; start(load); }));
}

function table(headings, rows, emptyText) {
  if (!rows.length) return el("p", { class: "muted" }, emptyText);
  return el("div", { class: "scroll" }, el("table", {},
    el("thead", {}, el("tr", {}, headings.map((h) => el("th", {}, h)))),
    el("tbody", {}, rows.map((cells) => el("tr", {}, cells.map((c) => el("td", {}, c)))))));
}

function productRow(product) {
  const remove = el("button", { class: "link danger", onclick: () => {
    if (!confirm(`Delete ${product.name}? This can't be undone.`)) return;
    run(remove, async () => {
      await api("DELETE", `/products/${product.slug}/`);
      toast("Product deleted");
      productPage = 1;
      await load();
    });
  } }, "Delete");
  return [
    el("a", { href: `/products/${product.slug}/` }, product.name),
    money(product.price), String(product.stock), product.is_active ? "Visible" : "Hidden",
    el("span", { class: "row" }, el("button", { class: "link", onclick: () => edit(product) }, "Edit"), remove),
  ];
}

function edit(product) {
  const button = el("button", { class: "button" }, product ? "Save changes" : "Add product");
  const form = el("form", { class: "form" },
    el("h1", {}, product ? `Edit ${product.name}` : "Add product"),
    field("Name", "name", { value: product?.name, maxlength: 160 }),
    field("Category", "category", { tag: "select" }),
    field("Price (₹)", "price", { type: "number", min: 1, step: "0.01", value: product?.price }),
    field("Stock", "stock", { type: "number", min: 0, value: product?.stock }),
    field("Description", "description", { tag: "textarea", rows: 5, required: false, value: product?.description }),
    field("Photo (up to 5 MB)", "image", { type: "file", accept: "image/*", required: false }),
    el("label", { class: "check" }, el("input", { type: "checkbox", name: "is_active", checked: product ? product.is_active : true }), "Visible in the shop"),
    el("div", { class: "row" }, button, el("button", { type: "button", class: "link", onclick: () => start(load) }, "Back")));
  form.category.append(...categories.map((c) => el("option", { value: c.id, selected: c.id === product?.category }, c.name)));

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    run(button, async () => {
      showFieldErrors(form, null);
      const data = new FormData(form);
      data.set("is_active", form.is_active.checked);
      if (!data.get("image").size) data.delete("image");
      // Send only what changed. Otherwise saving a new description would also send the stock
      // number from when this form opened, undoing any sales made since.
      if (product) {
        for (const name of ["name", "category", "price", "stock", "description", "is_active"]) {
          if (data.get(name) === String(product[name])) data.delete(name);
        }
      }
      try {
        if (product) await api("PATCH", `/products/${product.slug}/`, data);
        else await api("POST", "/products/", data);
      } catch (error) {
        return showFieldErrors(form, error);
      }
      toast(product ? "Changes saved" : "Product added");
      await load();
    });
  });
  draw(form);
}

start(load);
