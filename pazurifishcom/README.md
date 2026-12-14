# Pazuri Fish Reconstruction

This workspace contains a reconstructed storefront for Pazuri Fish, based on the live website and the supplied reference reconstruction.

## Frontend

The storefront is in the `frontend` folder.

### Local development

```bash
cd frontend
npm install
npm run dev -- --host 0.0.0.0 --port 5173
```

### Environment

Create a local frontend env file:

```bash
cp .env.example .env
```

The frontend reads `VITE_API_BASE_URL`. Production builds use the Render API URL in
`frontend/.env.production`; local development uses the Vite `/api` proxy, which
targets `http://127.0.0.1:5001` by default. Set `VITE_API_PROXY_TARGET` when the
backend is running at another address.

### Testing

```bash
npm test
npm run build
```

### cPanel static hosting

Build the frontend with `npm run build` and upload the contents of `frontend/dist/`
to the cPanel document root (commonly `public_html`). The public `.htaccess` file
provides SPA fallback routing for client-side paths such as `/loyalty`. Set the
backend's `FRONTEND_URL` to the deployed storefront's exact HTTPS origin; add any
other permitted origins to `CORS_ORIGINS`.

## Backend

The Flask API scaffold is in the `backend` folder.

### Local development

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest -q
```

### Environment

```bash
cp .env.example .env
```

### Notes

- Live database configuration and credentials must be verified before deployment; test runs should use an isolated database.
- Admin image uploads use Cloudinary and return 503 until all three Cloudinary credentials are configured. They no longer fall back to instance-local storage.
- Product creation uses authenticated `POST /api/admin/products` multipart form data with an `image` file; updates can replace it with an optional image file on `PUT /api/admin/products/<id>`. The API validates JPG, PNG, and WebP files (up to 5 MB), uploads them to Cloudinary, and stores the returned secure URL internally.
- Admin sessions are stored as token hashes in the database, expire after 12 hours, and can be used across backend workers.
- Permanent product bulk deletion is available only to authenticated administrators at `POST /api/admin/products/bulk-delete`; it requires the exact confirmation phrase `DELETE PRODUCTS PERMANENTLY`, preserves order and sale line items without live product links, removes product references from offers/deals/articles, and queues only provably exclusive Cloudinary images for cleanup.
- The admin dashboard has one canonical entry point at `/admin`; the legacy `/admin/dashboard` route redirects there. Hero, category, offer, deal, and blog deletes commit transactionally, return database errors with their real status, and queue Cloudinary cleanup only when no other site content references the asset. Category deletion with products accepts a `reassign_to` category ID in the JSON body.
- Successful API mutations invalidate cached reads. Default catalog/content seeding is guarded by a persistent one-time `AdminSetting` marker so deleted defaults are not recreated on later restarts.
- Business reset is a separate staged operation: `POST /api/admin/business-reset/prepare` stores and verifies a compressed database snapshot, `GET /api/admin/business-reset/<run_id>/backup` downloads it, and `POST /api/admin/business-reset/<run_id>/execute` requires the exact phrase `RESET BUSINESS DATA`. Execution is refused if the data changed after preparation or the backup cannot be verified. Wallet/loyalty balances and ledgers, customer records, recharge requests, and product/catalog data are preserved; inventory is zeroed only when explicitly selected.
- The frontend is designed to work with the original brand palette and sections, but the catalogue, contact details and business hours are intentionally marked as needing business verification.

### Business hours, accounts, and order notifications

- Admins can update the weekly Nairobi schedule, pause online ordering, or manually set the shop status from the existing Admin Settings page. Public status is available at `GET /api/business-hours`; `POST /api/orders` independently enforces the current `can_order` status before creating an order or changing inventory. The default schedule is Monday–Saturday 09:00–21:00 and Sunday 10:00–20:00 Africa/Nairobi time.
- Customer accounts continue to use the existing customer authentication token. The `/account` page reuses the rewards account and shows order history from authenticated `GET /api/customer/orders`; order data is scoped to the signed-in customer.
- Browser push requires HTTPS, a registered admin device, and `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, and `VAPID_CLAIMS_EMAIL`. Configure the key pair outside the repository and then enable push in Admin Settings. Browser support and notification permission are required.
- Optional email order notifications use `ORDER_NOTIFICATION_EMAIL`, `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, and `MAIL_PASSWORD`; `MAIL_FROM` is optional. Optional WhatsApp notifications require `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ADMIN_NUMBER`, `WHATSAPP_ORDER_TEMPLATE`, `WHATSAPP_TEMPLATE_LANGUAGE`, and `WHATSAPP_API_VERSION`, with a provider-approved template matching the order-number, total, and payment-status parameters. These providers remain inactive until configured.
- The notification feature adds push-subscription and delivery-history tables through the existing additive schema initialization. Before deploying backend code that creates these tables to production, verify a restorable database backup and review the staging result. Do not reset or replace the production database; business hours themselves are stored in the existing `admin_settings` table.

### SumsPay payments

- SumsPay server-to-server requests use `Authorization: Bearer ${SUMSPAY_API_KEY}` against `https://pay-api.sumspos.com`; the backend does not request, cache, or refresh OAuth access tokens. Configure `SUMSPAY_API_KEY`, `SUMSPAY_ENVIRONMENT` (`test`/`sandbox` or `production`), and `SUMSPAY_BASE_URL` in Render. Use only a matching combined secret key (`sp_test_sk_...` or `sp_live_sk_...`), never an `sp_*_at_` access token. The previous OAuth variables remain temporarily available for rollback but are not read by payment operations. Do not expose provider keys to browser/mobile code or logs.
- The webhook receiver at `POST /api/webhooks/sumspay2` (with the prior `/api/webhooks/sumspay` path retained as an alias) requires `SUMSPAY_WEBHOOK_SECRET`, verifies `SumsPay-Signature` against the raw request body, rejects stale/invalid signatures, and handles duplicate events transactionally. Render must hold the secret directly as an environment variable; do not put production values in source or Postman files.
- Guest checkout remains supported, with payer phone matching the order phone. Collections use the existing `/v1/collections` endpoint, minor-unit KES amounts, a persisted `Idempotency-Key`, and a unique order reference. Attempts use the additive `sumspay_payment_attempts` table; the existing payment table and customer/order data are retained.
- Payment status checks require `collections:read`; collection creation requires `collections:write`. A key used for both must have both scopes. Webhook delivery uses the separate `SUMSPAY_WEBHOOK_SECRET`; `webhooks:manage` is only needed if managing webhooks through the provider API. Scope grants and key expiry/revocation must be verified by SumsPay; access denials are reported without exposing the key.
- Customer and guest status checks are scoped to the order owner/phone, poll no faster than every three seconds, and stop provider polling after two minutes. Verified webhook events remain the primary update path. Only a provider-confirmed result matching the amount and currency due for the order marks it paid; pending, failed, expired, reversed, or mismatched results do not.
- Restrict SumsPay's allowed addresses to the Render service's actual outbound IPs, not its inbound IPs. A stable outbound IP must be provisioned and confirmed from the deployed service before production readiness; this workspace cannot inspect the Render service's current egress configuration. Never put secrets in frontend variables. No live API or customer payment test has been performed.
- The test-only Postman collection is at [backend/postman/SumsPay-Webhooks.postman_collection.json](./backend/postman/SumsPay-Webhooks.postman_collection.json). It defaults to localhost and creates signatures in a pre-request script from the active environment's `sumspayWebhookSecret`; use only a test secret and a local test database with matching test payment rows. Confirm SumsPay's official webhook acknowledgement contract before production activation.

### Database

The database migration and emergency replication architecture is documented in [DATABASE_ARCHITECTURE.md](./DATABASE_ARCHITECTURE.md).
