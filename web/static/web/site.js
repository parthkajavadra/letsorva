// Runs on every page: the number next to Cart.
import { api } from "./api.js";
import { setCartCount, signedIn } from "./ui.js";

if (signedIn) {
  api("GET", "/cart/").then((cart) => setCartCount(cart.count)).catch(() => {});
}
