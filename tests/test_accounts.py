from rest_framework.test import APIClient

from accounts.models import User

from .helpers import PASSWORD, ShopTestCase


class AccountTests(ShopTestCase):
    new_user = {"email": "New@Test.in", "name": "New", "password": PASSWORD}

    def test_register_hashes_the_password_and_never_returns_it(self):
        response = self.client.post("/api/auth/register/", self.new_user)
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("password", response.data)
        user = User.objects.get(email="new@test.in")
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.check_password(PASSWORD))

    def test_nobody_can_register_as_admin(self):
        self.client.post("/api/auth/register/", {**self.new_user, "is_staff": True, "is_superuser": True})
        user = User.objects.get(email="new@test.in")
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_nobody_can_promote_themselves(self):
        self.as_user(self.customer)
        self.client.patch("/api/auth/me/", {"role": "seller", "is_staff": True, "name": "Renamed"}, format="json")
        self.customer.refresh_from_db()
        self.assertEqual((self.customer.role, self.customer.is_staff, self.customer.name), ("customer", False, "Renamed"))

    def test_weak_password_and_duplicate_email_are_refused(self):
        weak = self.client.post("/api/auth/register/", {**self.new_user, "password": "12345678"})
        self.assertIn("password", weak.data)
        duplicate = self.client.post("/api/auth/register/", {**self.new_user, "email": "CUSTOMER@test.in"})
        self.assertEqual(duplicate.data["email"], ["An account with this email already exists."])
        invalid = self.client.post("/api/auth/register/", {**self.new_user, "email": "not-an-email"})
        self.assertIn("email", invalid.data)

    def test_browser_login_and_logout(self):
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        login = self.client.post("/api/auth/login/", {"email": "Customer@test.in", "password": PASSWORD})
        self.assertEqual(login.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me/").data["email"], "customer@test.in")
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_wrong_password_and_unknown_email_look_the_same(self):
        wrong = self.client.post("/api/auth/login/", {"email": "customer@test.in", "password": "nope"})
        unknown = self.client.post("/api/auth/login/", {"email": "nobody@test.in", "password": "nope"})
        self.assertEqual((wrong.status_code, wrong.data), (unknown.status_code, unknown.data))

    def test_login_attempts_are_limited(self):
        codes = [self.client.post("/api/auth/login/", {"email": "a@b.in", "password": "x"}).status_code for _ in range(11)]
        self.assertEqual(codes[-1], 429)

    def test_browser_requests_need_a_csrf_token(self):
        strict = APIClient(enforce_csrf_checks=True)
        self.assertEqual(strict.post("/api/auth/login/", {"email": "customer@test.in", "password": PASSWORD}).status_code, 403)
        strict.login(username="customer@test.in", password=PASSWORD)
        self.assertEqual(strict.post("/api/cart/items/", {"product": self.lamp.pk}).status_code, 403)

    def test_jwt_login(self):
        tokens = self.client.post("/api/auth/token/", {"email": "customer@test.in", "password": PASSWORD}).data
        phone_app = APIClient(headers={"Authorization": f"Bearer {tokens['access']}"})
        self.assertEqual(phone_app.get("/api/auth/me/").data["email"], "customer@test.in")
