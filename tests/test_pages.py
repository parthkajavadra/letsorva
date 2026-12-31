from .helpers import ShopTestCase


class PageTests(ShopTestCase):
    def test_public_pages_open_and_private_pages_ask_for_login(self):
        for path in ["/", "/shop/", "/contact/", "/delivery/", "/returns/", "/privacy/", "/terms/", "/forgot-password/",
                     "/health/", "/robots.txt", "/sitemap.xml", "/login/", "/register/", f"/products/{self.lamp.slug}/", "/api/docs/", "/api/schema/"]:
            self.assertEqual(self.client.get(path).status_code, 200, path)
        for path in ["/cart/", "/checkout/", "/orders/", "/orders/LS-1/", "/seller/", "/account/"]:
            self.assertRedirects(self.client.get(path), f"/login/?next={path}")

    def test_home_shows_products_for_sale(self):
        self.assertContains(self.client.get("/"), "Blue lamp")

    def test_product_page_has_its_own_title_and_missing_ones_are_404(self):
        self.assertContains(self.client.get(f"/products/{self.lamp.slug}/"), "<title>Blue lamp · Letsorva</title>")
        self.assertContains(self.client.get("/products/nope/"), "We can’t find that page", status_code=404)

    def test_admin_uses_the_store_login(self):
        self.assertRedirects(self.client.get("/admin/", follow=True), "/login/?next=/admin/")
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get("/admin/", follow=True).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/admin/").status_code, 200)
