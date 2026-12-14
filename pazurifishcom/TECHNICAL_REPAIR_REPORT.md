# Pazuri Fish Technical Repair Report

## 1. Problems Identified

- The tracked backend source files were absent from the active workspace.
- The public bottom navigation had a five-item layout with Categories and a separate PLUS action.
- The category model used legacy “Fish & Craft Kitchen” naming.
- The public website had no article routes or blog CMS.
- The product endpoint returned all available products without pagination or request filters.
- Admin blog functionality was not present.

## 2. Root Causes

- The backend source tree was deleted in the working tree, while deployment configuration still referenced Flask modules.
- The bottom navigation action was implemented as a separate floating PLUS button.
- Category display mapping did not include the five requested category names.
- No BlogArticle model or blog blueprint existed.
- The product endpoint did not paginate or accept category/search parameters.

## 3. Files Modified

- `backend/app/__init__.py`
- `backend/app/models.py`
- `backend/app/routes/blog.py` (created)
- `backend/app/routes/products.py`
- `frontend/src/App.tsx`
- `frontend/src/App.test.tsx`
- `frontend/src/index.css`
- `frontend/src/lib/api.ts`
- `frontend/src/storefront/AdminDashboard.tsx`
- `frontend/src/storefront/shared.tsx`

The tracked Flask backend source was restored from the current Git baseline before repairs.

## 4. Files Safely Removed

- No business or source files were deleted.
- No products, orders, customers, images, or database records were deleted.

## 5. New Files Created

- `backend/app/routes/blog.py`
- `TECHNICAL_REPAIR_REPORT.md`

## 6. Database Migration

- The SQLAlchemy `BlogArticle` model creates `blog_articles` through `db.create_all()`:
  - title, slug, description, featured image, content
  - category, status, scheduled/publication dates
  - SEO fields, author, related product IDs, gallery, and views
- No migration framework is currently present, so no destructive migration was run.

## 7. API Endpoints

- `GET /api/blog`
- `GET /api/blog/<slug>`
- `GET /api/admin/blog`
- `POST /api/admin/blog`
- `PUT /api/admin/blog/<id>`
- `DELETE /api/admin/blog/<id>`
- `GET /api/products?page=&per_page=&category=&search=`

## 8. Admin Authentication

- Existing administrator authentication was restored and retained.
- Protected blog operations use `get_authenticated_admin()`.
- The login flow uses the existing POST `/api/auth/login` endpoint and bearer token.
- Unauthorized protected blog requests return HTTP 401.
- No password or secret was added to source code or this report.

## 9. Blog CMS

Implemented:

- Public `/blog` and `/blog/<slug>` pages
- Public article search
- Published-article listing and article view tracking
- Related article display
- Admin Blog Management tab
- Article create/edit/delete
- Draft and published states
- Title, slug, description, featured image, alt text, category, HTML content, and SEO fields

Implemented:

- Secure backend image upload endpoint using existing Cloudinary environment variables
- 5 MB upload validation and allowed image MIME validation
- Cloudinary automatic format and quality optimization
- Rich editor formatting controls, image insertion, and featured-image preview
- Scheduled article state and due-publication promotion

## 10. Product Loading

- Product API accepts pagination and category/search parameters.
- Product API can be cached and retried by the existing frontend API client.
- Product query ordering includes featured products before the remaining available products.

Production cold-start, database, and external image latency still require live-environment measurement.

## 11. Checkout Printing

- Existing checkout and printing code was preserved.
- Added `beforeprint` and `afterprint` lifecycle handling and printing state retention.
- Order creation remains separate from printing, so a canceled or interrupted print does not affect order persistence.

## 12. Mobile Responsive Fixes

- Added global border-box sizing and image constraints.
- Added article and table overflow handling.
- Reduced five mobile navigation items to an evenly divided fixed-width pill.
- Removed the separate PLUS action and Categories shortcut.
- Added vertical scroll clearance for fixed navigation.
- The root viewport uses overflow clipping, but the report does not treat this as a substitute for live overflow debugging.

## 13. Category Presentation

- Categories now map legacy fish/crustacean and kitchen names to:
  - Raw Fish Butchery
  - Fish and Crustaceans
  - Kitchen
  - Combos
  - Others
- Existing category identifiers and product relationships were not deleted or replaced.

## 14. Tests Performed

- Frontend production build: passed.
- Backend Python compilation: passed.
- Backend API tests: 14 passed, 18 warnings.
- Public blog smoke test: HTTP 200.
- Protected blog write smoke test: HTTP 401.
- Frontend tests: 24/24 passed.
- Backend tests: 14/14 passed after the blog CRUD tests were added.
- Browser mobile smoke test: 320, 360, 375, 390, 414, and 430 px returned no horizontal overflow.
- Browser navigation: five mobile items verified: Home, Shop, Cart, Rewards, Blog.
- Browser blog route: `/blog` loaded with the public journal heading.

## 15. Remaining Problems

- Live Cloudinary credentials still require production verification.
- Live physical printing requires device/browser testing.
- Scheduled publication promotion runs when public/admin blog routes are accessed; a dedicated worker could add stronger guarantees.
- Product and database performance need live Render/PostgreSQL timings.
- iOS safe-area behavior and slow-network production testing require live device access.

## 16. Deployment Environment Changes

The following existing variables should remain configured:

- `DATABASE_URL`
- `SECRET_KEY`
- `JWT_SECRET_KEY`
- `ADMIN_PASSWORD`
- `ADMIN_ALLOWED_EMAILS`
- `CORS_ORIGINS`
- `FRONTEND_URL`
- `VITE_API_BASE_URL`

Set `ADMIN_PROVISION_TOKEN` and use `/api/auth/provision-admin` only as a protected recovery process when credentials must be initialized or reset.

## 17. Admin Dashboard and Delete Hardening

- `/admin` is the canonical dashboard route; `/admin/dashboard` redirects to it. The dashboard retains its authenticated login/logout flow and existing section navigation.
- Product, bulk-product, category, offer, deal, hero, and blog UI deletes use the shared authenticated admin API methods. Partial bulk responses keep unconfirmed products selected for retry.
- Category deletion with referenced products reassigns them using the `reassign_to` JSON field before deleting the category.
- Backend content deletions use a shared transaction helper. Database errors roll back the delete and return an explicit status; Cloudinary cleanup is queued only for assets without other references. A post-commit cleanup failure leaves the database deletion successful and reports cleanup as pending.
- Successful API mutations invalidate the shared frontend GET cache, preventing a deleted item from returning from a stale cached list after navigation or a later login.
- One-time default catalog/content seeding is persisted in `AdminSetting`. Existing database content suppresses initial seeding, and a completed seed is not repeated after content is later deleted and the backend restarts.
- Mobile header layout keeps branding at the left and positions the existing hamburger followed by the cart at the right. Each has a separate 48x48 px target; the existing drawer and cart behavior are retained.
- Latest validation: frontend suite passed (42 passed, 3 skipped), configured frontend lint passed, backend `tests/` suite passed (41 passed), and the production frontend build passed. Existing Lightning CSS warnings about escaped `grid-3`/`grid-4` selectors remain.
- Browser preview checks at 320, 360, 390, and 430 px confirmed the requested mobile order, no horizontal overflow, and working drawer/cart interactions; at 1024 px desktop navigation remained visible. Preview API requests from the local origin were blocked by production CORS, so this did not test production mutations.
- An unrestricted backend `pytest` collection also discovers unrelated nested projects and fails on their import paths; restricting collection to the backend's `tests/` directory passes.
- The repository-wide TypeScript check currently fails on existing type errors across unrelated components and test helpers; it reports no errors in the new deletion-handler code.
- No authenticated destructive tests were run against production data. Deployment status and live media cleanup still require separate production verification.

## 18. Final Deletion and Mobile Header Verification

### Results and scope

- The previous frontend deletion handlers were not fully reliable: successful mutations could leave stale GET responses in the shared cache, and startup defaults could be seeded again after records were deleted. Both paths are now guarded by regression tests and fixes.
- Single deletion is covered for hero content, blog articles, and products, including direct database absence or fresh API reads. Category, offer, and deal delete endpoints also use the shared transactional deletion helper and are covered by the backend API suite.
- Product bulk deletion tests exercise 2, 3, 5, 10, and 21 selected records, verify the response and fresh backend results, preserve unselected products, and exercise logout/login. Duplicate IDs are deduplicated. Frontend batch-helper coverage verifies the 1000-ID API limit is split into sequential batches (including a 1001-ID input); a 1000-row live-database deletion was not run.
- Restart persistence coverage deletes seeded products, hero slides, offers, and categories from a temporary SQLite database, logs out, recreates the app, logs back in, and checks both returned lists and database rows. This verifies local code behavior, not the live Render database.
- Shared media is retained while referenced elsewhere. Failed Cloudinary cleanup is represented as pending cleanup after the database transaction has committed; it does not turn a successful database delete into a false failure.
- No production database query or destructive production request was performed. Production deletion persistence, actual Render deployment state, and live Cloudinary cleanup remain unverified. Local browser requests to the production API were blocked by CORS.

### Mobile header

- The browser preview showed logo/branding on the left and the hamburger then cart at the far right at 320, 360, 390, and 430 px; both controls were 48x48 px with no horizontal overflow.
- The existing drawer opened and showed Home, Shop, Rewards, Blog, and Settings; its close/navigation behavior and cart opening were exercised. At 1024 px the desktop navigation remained visible. These are local preview checks, not production-device checks.

### Files inspected

- Frontend: `frontend/src/App.tsx`, `frontend/src/App.css`, `frontend/src/App.test.tsx`, `frontend/src/index.css`, `frontend/src/lib/api.ts`, `frontend/src/lib/api.test.ts`, `frontend/src/lib/product-delete-batches.ts`, `frontend/src/lib/product-delete-batches.test.ts`, and `frontend/src/storefront/AdminDashboard.tsx`.
- Backend: `backend/app/__init__.py`, `backend/app/admin_deletions.py`, `backend/app/business_reset.py`, `backend/app/models.py`, `backend/app/routes/admin.py`, `backend/app/routes/products.py`, `backend/app/routes/categories.py`, `backend/app/routes/content.py`, `backend/app/routes/offers.py`, `backend/app/routes/deals.py`, `backend/app/routes/blog.py`, `backend/app/routes/orders.py`, and `backend/tests/test_api.py`.
- Documentation: `README.md` and this report.

### Files changed for this work

- Frontend: `frontend/src/App.tsx`, `frontend/src/App.css`, `frontend/src/App.test.tsx`, `frontend/src/lib/api.ts`, and `frontend/src/lib/api.test.ts`.
- Backend: `backend/app/__init__.py`, `backend/app/admin_deletions.py`, `backend/app/business_reset.py`, `backend/app/routes/products.py`, `backend/app/routes/categories.py`, `backend/app/routes/content.py`, `backend/app/routes/offers.py`, `backend/app/routes/deals.py`, `backend/app/routes/blog.py`, and `backend/tests/test_api.py`.
- Documentation: `README.md` and `TECHNICAL_REPAIR_REPORT.md`.

The admin order DELETE endpoint is a cancellation operation, not a physical-delete control in the active dashboard; no dashboard order-delete UI calls it. The repository-wide TypeScript check remains blocked by pre-existing errors outside the deletion changes. No files were pushed or deployed as part of this verification.
