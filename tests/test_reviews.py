from orders.models import Order
from reviews.models import Review

from .helpers import ShopTestCase


class ReviewTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/api/products/{self.lamp.slug}/reviews/"

    def buy(self, status="delivered"):
        number = self.make_order()
        Order.objects.filter(number=number).update(status=status)
        return number

    def review(self, stars=5, **words):
        return self.client.post(self.url, {"stars": stars, **words})

    def test_only_customers_who_received_it_can_review(self):
        self.assertEqual(self.review().status_code, 401)
        number = self.buy("shipped")
        for status in ["pending", "paid", "shipped", "cancelled", "returned"]:
            Order.objects.filter(number=number).update(status=status)
            self.assertEqual(self.review().status_code, 403, status)
            self.assertFalse(self.client.get(self.url).data["can_review"])
        Order.objects.filter(number=number).update(status="delivered")
        self.assertTrue(self.client.get(self.url).data["can_review"])
        self.assertEqual(self.review(4, comment="Warm light").status_code, 201)
        self.assertEqual(self.client.post(f"/api/products/{self.rug.slug}/reviews/", {"stars": 5}).status_code, 403)
        self.as_user(self.stranger)
        self.assertEqual(self.review().status_code, 403)

    def test_a_second_review_replaces_the_first(self):
        self.buy()
        self.review(2, comment="Broken")
        self.assertEqual(self.review(5).status_code, 200)
        review = Review.objects.get()
        self.assertEqual((review.stars, review.comment), (5, ""))

    def test_stars_and_comment_are_checked(self):
        self.buy()
        for stars in [0, 6, -1, "", "many"]:
            self.assertEqual(self.review(stars).status_code, 400, stars)
        self.assertEqual(self.review(5, comment="x" * 1001).status_code, 400)
        self.assertEqual(Review.objects.count(), 0)

    def test_everyone_reads_the_average_and_first_names(self):
        self.customer.name = "Meera Shah"
        self.customer.save()
        for user, stars in [(self.customer, 5), (self.stranger, 4), (self.other_seller, 4)]:
            Review.objects.create(product=self.lamp, user=user, stars=stars)
        data = self.client.get(self.url).data
        self.assertEqual((data["count"], data["average"], data["mine"], data["can_review"]), (3, 4.3, None, False))
        self.assertEqual(data["results"][-1]["author"], "Meera")
        self.assertNotIn("Shah", str(data))
        self.assertNotIn("@", str(data))
        self.as_user(self.customer)
        self.assertEqual(self.client.get(self.url).data["mine"]["stars"], 5)

    def test_no_reviews_and_hidden_products(self):
        self.assertIsNone(self.client.get(self.url).data["average"])
        self.lamp.is_active = False
        self.lamp.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_who_can_delete(self):
        for user, status in [(None, 401), (self.stranger, 404), (self.seller, 404), (self.customer, 204), (self.admin, 204)]:
            review = Review.objects.create(product=self.lamp, user=self.customer, stars=1)
            self.as_user(user)
            self.assertEqual(self.client.delete(f"/api/reviews/{review.pk}/").status_code, status)
            Review.objects.all().delete()

    def test_the_number_of_queries_stays_the_same(self):
        for user in [self.customer, self.stranger, self.seller]:
            Review.objects.create(product=self.lamp, user=user, stars=3)
        with self.assertNumQueries(5):
            self.client.get(self.url)

    def test_a_delivered_order_links_to_the_product(self):
        number = self.buy()
        item = lambda: self.client.get(f"/api/orders/{number}/").data["items"][0]["product_slug"]
        self.assertEqual(item(), self.lamp.slug)
        self.lamp.is_active = False
        self.lamp.save()
        self.assertIsNone(item())
