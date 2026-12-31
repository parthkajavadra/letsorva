// The reviews on a product page: the average, my own review and everyone's.
import { api } from "./api.js";
import { app, date, el, field, pager, run, showFieldErrors, toast } from "./ui.js";

const stars = (count) =>
  el("span", { class: "stars", role: "img", "aria-label": `${count} out of 5 stars` }, "★".repeat(count), el("span", {}, "★".repeat(5 - count)));

export function reviews(slug) {
  const path = `/products/${slug}/reviews/`;
  const section = el("section", { id: "reviews" });

  async function load(page = 1) {
    const data = await api("GET", `${path}?page=${page}`);
    section.replaceChildren(
      el("h2", {}, "Reviews"),
      data.count ? el("p", { class: "row" }, el("strong", {}, el("span", { class: "stars", "aria-hidden": "true" }, "★ "), `${data.average} out of 5`),
        el("span", { class: "muted" }, data.count === 1 ? "1 review" : `${data.count} reviews`)) : el("p", { class: "muted" }, "No reviews yet."),
      ...[data.can_review && writeForm(data.mine),
        el("ul", { class: "lines reviews" }, data.results.map((review) => line(review, review.id === data.mine?.id))),
        pager(data, (next) => load(next).catch((error) => toast(error.message, true)))].filter(Boolean),
    );
  }

  function line(review, isMine) {
    const remove = el("button", { class: "link danger", onclick: () => {
      if (!confirm(isMine ? "Delete your review?" : `Delete the review by ${review.author}?`)) return;
      run(remove, async () => {
        await api("DELETE", `/reviews/${review.id}/`);
        await load();
        toast("Review deleted");
      });
    } }, "Delete");
    return el("li", {}, el("div", { class: "grow" },
      el("p", { class: "row" }, stars(review.stars), el("strong", {}, isMine ? "You" : review.author), el("span", { class: "muted" }, date(review.created_at))),
      review.comment && el("p", { class: "words" }, review.comment)),
    (isMine || "staff" in app.dataset) && remove);
  }

  function writeForm(mine) {
    const labels = [1, 2, 3, 4, 5].map((n) =>
      el("label", {}, el("input", { type: "radio", name: "stars", value: n, required: true, checked: mine?.stars === n, "aria-label": n === 1 ? "1 star" : `${n} stars` }), "★"));
    const paint = () => {
      const chosen = labels.findIndex((label) => label.firstChild.checked);
      labels.forEach((label, index) => label.classList.toggle("on", index <= chosen));
    };
    const save = el("button", { class: "button" }, mine ? "Update review" : "Post review");
    const form = el("form", { class: "form", onsubmit: (event) => {
      event.preventDefault();
      run(save, async () => {
        const words = Object.fromEntries(new FormData(form));
        try {
          await api("POST", path, { ...words, stars: Number(words.stars) });
        } catch (error) {
          if (error.status !== 400) throw error;
          return showFieldErrors(form, error);
        }
        await load();
        toast("Thank you for your review");
      });
    } },
    el("fieldset", { class: "star-input", onchange: paint }, el("legend", {}, mine ? "Your review" : "You bought this. How is it?"), labels),
    field("Comment (optional)", "comment", { tag: "textarea", rows: 3, maxlength: 1000, required: false, value: mine?.comment }),
    save);
    paint();
    return form;
  }

  load().then(
    () => location.hash === "#reviews" && section.scrollIntoView(),
    () => section.remove(), // the product can still be bought without its reviews
  );
  return section;
}
