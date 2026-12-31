import { api } from "../api.js";
import { app, badge, date, draw, el, money, run, start, toast, totals } from "../ui.js";

const path = `/orders/${app.dataset.number}/`;

function show(order) {
  document.title = `${order.number} · Letsorva`;
  const canCancel = order.status === "pending" || order.status === "paid";
  draw(
    el("h1", {}, `Order ${order.number}`),
    el("p", {}, badge(order), ` Placed ${date(order.created_at)}`),
    order.refund && el("p", { class: "notice" }, order.refund === "sent"
      ? "We've sent your refund. Banks usually take 5 to 7 working days to show it."
      : "We're preparing your refund and will email you when it's sent."),
    order.courier && el("p", {}, `${order.status === "paid" ? "Courier booked:" : "Shipped with"} ${order.courier}. `, order.tracking_number && `Tracking number: ${order.tracking_number} `,
      order.tracking_url && el("a", { href: order.tracking_url, target: "_blank", rel: "noopener" }, "Track your parcel")),
    el("div", { class: "split" },
      el("div", {},
        el("ul", { class: "summary" }, order.items.map((item) =>
          el("li", {}, el("span", {}, `${item.quantity} × ${item.product_name}`,
            order.status === "delivered" && item.product_slug && [" ", el("a", { href: `/products/${item.product_slug}/#reviews` }, "Write a review")]), el("span", {}, money(item.line_total))))),
        totals(order),
        order.status === "pending" && payButton(),
        order.documents.length > 0 && el("p", { class: "row" }, order.documents.map((kind) =>
          el("a", { href: `/orders/${order.number}/${kind.replace("_", "-")}/`, target: "_blank" }, kind === "invoice" ? "View invoice" : "View credit note"))),
        canCancel && cancelButton(order)),
      el("aside", { class: "panel" }, el("h2", {}, "Delivering to"),
        el("p", {}, order.full_name, el("br"), order.address, el("br"), `${order.city}, ${order.state} ${order.pincode}`, el("br"), order.phone),
        el("a", { href: `/help/new/${order.number}/` }, "Get help with this order"))));
}

function payButton() {
  const area = el("div", { class: "row" });
  const pay = el("button", { class: "button", onclick: () => run(pay, async () => {
    const payment = await api("POST", path + "pay/");
    if (payment.gateway === "razorpay") await openRazorpay(payment);
    else area.replaceChildren(...testGateway());
  }) }, "Pay now");
  area.append(pay);
  return area;
}

function cancelButton(order) {
  const cancel = el("button", { class: "link danger", onclick: () => {
    if (!confirm(order.status === "paid" ? "Cancel this order and get a full refund?" : "Cancel this order?")) return;
    run(cancel, async () => {
      show(await api("POST", path + "cancel/"));
      toast("Order cancelled");
    });
  } }, "Cancel order");
  return el("p", {}, cancel);
}

async function confirmPayment(result) {
  show(await api("POST", path + "pay/confirm/", result));
  toast("Payment received. Thank you!");
}

function testGateway() {
  const choice = (label, outcome, style) => {
    const button = el("button", { class: style, onclick: () => run(button, () => confirmPayment({ outcome })) }, label);
    return button;
  };
  return [
    el("p", { class: "muted full" }, "Test payment: no real money moves. Choose what happens."),
    choice("Approve payment", "success", "button"),
    choice("Decline payment", "failure", "button quiet"),
  ];
}

async function openRazorpay({ key, order_id, amount, currency }) {
  if (!window.Razorpay) {
    await new Promise((resolve, reject) => {
      const script = el("script", { src: "https://checkout.razorpay.com/v1/checkout.js", onload: resolve,
        onerror: () => reject(new Error("The payment window couldn't load. Please try again.")) });
      document.head.append(script);
    });
  }
  new window.Razorpay({
    key, order_id, amount, currency, name: "Letsorva", theme: { color: "#013a26" },
    // Our server checks the signature in this result before it marks the order paid.
    handler: (result) => start(() => confirmPayment(result)),
  }).open();
}

start(async () => show(await api("GET", path)));
