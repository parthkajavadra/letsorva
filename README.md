# Letsorva

An online store with Razorpay payments and a panel to run it.
Django, Django REST Framework, PostgreSQL (SQLite while developing) and plain JavaScript.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env            # then set SECRET_KEY to a long random value
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo
.venv/bin/python manage.py runserver
```

| Address | What it is |
| --- | --- |
| http://127.0.0.1:8000/ | The store |
| http://127.0.0.1:8000/manage/ | Your panel: orders, labels, products, complaints, sales report (admin account) |
| http://127.0.0.1:8000/admin/ | Django admin, for user accounts and permissions (admin account) |
| http://127.0.0.1:8000/api/docs/ | Every API endpoint, with a "Try it out" button |

## Demo accounts

All use the password `letsorva-demo-123`. They are for local use only: `seed_demo` refuses to run when `DEBUG=0`.

| Email | Role |
| --- | --- |
| `customer@letsorva.test` | Customer |
| `asha@letsorva.test` | Seller (Home, Kitchen), an ordinary customer unless `MULTIPLE_SELLERS=1` |
| `ravi@letsorva.test` | The same (Electronics, Stationery) |
| `admin@letsorva.test` | Admin |

## API

| Method and path | Purpose | Who |
| --- | --- | --- |
| `POST /api/auth/register/` | Create an account | Anyone |
| `POST /api/auth/login/`, `logout/` | Browser session | Anyone / signed in |
| `POST /api/auth/token/`, `token/refresh/` | JWT for other clients | Anyone |
| `POST /api/auth/password-reset/` | Email a reset link | Anyone |
| `GET`, `PATCH /api/auth/me/` | My profile | Signed in |
| `GET /api/products/` | List, search, filter, sort, paginate | Anyone |
| `POST /api/products/` | Create a product | Admins (or approved sellers) |
| `GET /api/products/<slug>/` | One product | Anyone |
| `PATCH`, `PUT`, `DELETE /api/products/<slug>/` | Change or delete | Its seller, admins |
| `GET /api/products/<slug>/reviews/` | Reviews and average | Anyone |
| `POST /api/products/<slug>/reviews/` | Write or replace my review | Customers whose order was delivered |
| `DELETE /api/reviews/<id>/` | Delete a review | Its author, admins |
| `/api/categories/` | Categories | Anyone reads, admins write |
| `GET /api/cart/` | My cart | Signed in |
| `POST /api/cart/items/` | Add to cart | Signed in |
| `PATCH`, `DELETE /api/cart/items/<id>/` | Change or remove | Its owner |
| `POST /api/orders/` | Check out (needs `Idempotency-Key`) | Signed in |
| `GET /api/orders/`, `/api/orders/<number>/` | My orders | Their owner |
| `POST /api/orders/<number>/cancel/` | Cancel before it ships (paid orders are refunded) | Its owner |
| `POST /api/orders/<number>/pay/`, `pay/confirm/` | Start and confirm payment | Its owner |
| `GET /api/orders/sales/` | My sold items | Sellers |
| `POST /api/payments/webhook/razorpay/` | Payment notifications | Razorpay (signed) |
| `POST /api/parcels/updates/` | Parcel updates | Shiprocket (secret token) |

Product list options: `search`, `category` (slug), `min_price`, `max_price`, `in_stock=true`,
`ordering` (`price`, `-price`, `name`, `created_at`), `page`, `page_size` (up to 60) and `mine=1`.

## Tests

```bash
.venv/bin/python manage.py test --parallel 4
```

This uses a temporary database, never yours. The five tests in `tests/test_concurrency.py` send requests
at the same moment and need PostgreSQL. Point `DATABASE_URL` at a PostgreSQL server to include them.

## Payments

With no Razorpay keys, the store uses a built-in **test gateway** where you choose "approve" or "decline".
It works only when `DEBUG=1`.

To try Razorpay, put your test keys in `.env`, restart and place a new order. The Razorpay code is tested
against simulated replies only, so rehearse with test keys before going live.

## Couriers

With no Shiprocket details, orders can be booked with a built-in **practice courier** (only when `DEBUG=1`), and a
button plays the courier's updates. With `SHIPROCKET_EMAIL` and `SHIPROCKET_PASSWORD` in `.env`, bookings are
**real and cost money, even on your own computer**: Shiprocket has no test mode. The Shiprocket code follows their
documentation and is tested against simulated replies only.

## Project layout

| Folder | What it holds |
| --- | --- |
| `accounts` | Sign up, sign in, password reset |
| `catalog` | Categories, products, search |
| `cart` | The shopping cart |
| `orders` | Checkout, stock, order status, emails |
| `payments` | Razorpay, refunds, webhook |
| `reviews` | Stars and comments from customers who received the product |
| `shipping` | Courier booking and tracking |
| `billing` | GST invoices, credit notes, tax report |
| `support` | Customers' help requests |
| `panel` | The owner's pages at `/manage/` |
| `web` | The shop's pages, styles and JavaScript |
| `letsorva` | Settings and main URLs |

## Deploy

On a server with Docker, copy `.env.example` to `.env`, fill it in, and run:

```bash
docker compose up -d --build
docker compose exec web python manage.py check --deploy
```

This starts PostgreSQL, the app, its scheduled jobs and Caddy, which sets up HTTPS. The second command lists missing settings.

## Good to know

- **Every paid order** emails the customer and the admins. The panel counts orders waiting to ship.
- **Emails** are printed in the terminal until you set `EMAIL_HOST`. To read them in a browser, run `mailpit`, set `EMAIL_HOST=localhost`, `EMAIL_PORT=1025` and `EMAIL_USE_TLS=0` in `.env`, restart, and open http://localhost:8025.
- **Delivery** is ₹79, free from ₹999. **Returns** are accepted for 7 days. Change all three in `.env`.
- **Other sellers** are switched off. Set `MULTIPLE_SELLERS=1` in `.env` to let people register as sellers; you approve each one in the admin.
- **Shipping labels** made by Letsorva show the address, not a courier barcode. Orders booked through Shiprocket use its official label instead. Fill in **Store details** in the panel, because it is the return address.
- **`requirements.lock`** has the exact versions the live server uses. After changing `requirements.txt`, install and run `.venv/bin/pip freeze > requirements.lock`.
- **The demo pictures** are drawings. Sellers upload real photos from the seller desk; they are resized and stripped of location data.
- **GST invoices** cover ordinary sales to customers in India. Not covered: invoices to businesses with their own GST number (B2B), e-way bills and e-invoicing.
- **Not built:** cash on delivery, partial refunds, guest checkout.
