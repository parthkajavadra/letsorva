from catalog.models import Product

from .helpers import ShopTestCase


class CatalogTests(ShopTestCase):
    def names(self, query):
        return [p["name"] for p in self.client.get("/api/products/" + query).data["results"]]

    def test_search_matches_every_word_in_any_order(self):
        self.assertEqual(self.names("?search=lamp blue"), ["Blue lamp"])
        self.assertEqual(self.names("?search=lamp green"), [])

    def test_filters_and_sorting(self):
        self.assertEqual(self.names("?min_price=500"), ["Red rug"])
        self.assertEqual(self.names("?max_price=500&category=home"), ["Blue lamp"])
        self.assertEqual(self.names("?ordering=price"), ["Blue lamp", "Red rug"])
        self.assertEqual(self.names("?ordering=-price"), ["Red rug", "Blue lamp"])
        Product.objects.filter(pk=self.rug.pk).update(stock=0)
        self.assertEqual(self.names("?in_stock=true"), ["Blue lamp"])

    def test_pagination_shows_every_product_exactly_once(self):
        Product.objects.bulk_create([
            Product(seller=self.seller, category=self.category, name=f"Item {n}", slug=f"item-{n}", price=100, stock=1)
            for n in range(28)
        ])  # 30 in total, most with the same price
        first = self.client.get("/api/products/?ordering=price").data
        self.assertEqual((first["count"], first["pages"], len(first["results"])), (30, 3, 12))
        seen = [name for page in (1, 2, 3) for name in self.names(f"?ordering=price&page={page}")]
        self.assertEqual((len(seen), len(set(seen))), (30, 30))
        self.assertEqual(self.client.get("/api/products/?page=99").status_code, 404)

    def test_listing_uses_a_fixed_number_of_queries(self):
        with self.assertNumQueries(2):  # one to count, one to fetch
            self.client.get("/api/products/")

    def test_seller_can_create_update_and_delete(self):
        self.as_user(self.seller)
        data = {"name": "Vase", "price": "250.00", "stock": 3, "category": self.category.pk, "seller": self.other_seller.pk}
        created = self.client.post("/api/products/", data)
        self.assertEqual(created.status_code, 201)
        product = Product.objects.get(slug=created.data["slug"])
        self.assertEqual(product.seller, self.seller)  # the "seller" sent above was ignored

        url = f"/api/products/{product.slug}/"
        self.assertEqual(self.client.patch(url, {"price": "300"}).data["price"], "300.00")
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_who_can_change_a_product(self):
        url = f"/api/products/{self.lamp.slug}/"
        for user, expected in [(None, 401), (self.customer, 403), (self.other_seller, 403), (self.seller, 200), (self.admin, 200)]:
            with self.subTest(user=str(user)):
                self.as_user(user)
                self.assertEqual(self.client.patch(url, {"description": "Edited"}).status_code, expected)

    def test_customers_cannot_create_products(self):
        self.as_user(self.customer)
        self.assertEqual(self.client.post("/api/products/", {"name": "X"}).status_code, 403)

    def test_hidden_products_are_only_visible_to_their_seller(self):
        Product.objects.filter(pk=self.lamp.pk).update(is_active=False)
        url = f"/api/products/{self.lamp.slug}/"
        self.assertEqual(self.names(""), ["Red rug"])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.as_user(self.seller)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.names("?mine=1"), ["Blue lamp"])

    def test_invalid_values_are_refused(self):
        self.as_user(self.seller)
        response = self.client.post("/api/products/", {"name": "X", "price": "-5", "stock": -1, "category": self.category.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {"price", "stock"})

    def test_only_admins_manage_categories(self):
        self.as_user(self.seller)
        self.assertEqual(self.client.post("/api/categories/", {"name": "A", "slug": "a"}).status_code, 403)
        self.as_user(self.admin)
        self.assertEqual(self.client.post("/api/categories/", {"name": "A", "slug": "a"}).status_code, 201)
        self.assertEqual(self.client.delete("/api/categories/home/").status_code, 409)  # still has products

    def test_products_are_visible_unless_told_otherwise(self):
        self.as_user(self.seller)
        data = {"name": "Vase", "price": "250", "stock": 3, "category": self.category.pk}
        for extra, expected in [({}, True), ({"is_active": "false"}, False)]:
            for kind in ["json", "multipart"]:
                reply = self.client.post("/api/products/", {**data, **extra}, format=kind)
                self.assertEqual(reply.data["is_active"], expected, kind)
