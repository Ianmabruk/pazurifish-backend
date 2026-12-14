# PAZURI FISH — API ROUTE AUDIT & MISMATCH REPORT

## Executive Summary
This document identifies all API route mismatches, CORS issues, and architectural problems between the frontend and backend.

---

## 1. FRONTEND API CONFIGURATION ISSUES

### 1.1 API Base URL Construction (CRITICAL)
**File:** `/frontend/src/storefront/shared.tsx` (lines 203-212)

```typescript
const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL
  || (import.meta.env.DEV ? '' : '')
).replace(/\/+$/, '')

export const apiUrl = (path: string) => {
  const base = API_BASE_URL
  const p = path.replace(/^\//, '')
  return base ? `${base}/${p}` : `/${p}`
}
```

**Production `.env.production`:** `VITE_API_BASE_URL=https://pazurifish-backend.onrender.com/api`

**Problem:** The frontend constructs URLs like `apiUrl('products')` → `https://pazurifish-backend.onrender.com/api/products`
But the backend blueprints are registered with `url_prefix='/api'`, so the actual backend route is `/api/products`.

**Result:** ✅ This actually WORKS correctly in production because VITE_API_BASE_URL already includes `/api`.

**However in DEVELOPMENT:**
- `VITE_API_BASE_URL` is not set (empty string)
- `apiUrl('products')` returns `/products`
- Vite proxy in `vite.config.ts` proxies `/api` → `http://127.0.0.1:5000`
- Frontend calls `/products` but proxy only handles `/api/*` → **404 in development!**

### 1.2 Duplicate/Inconsistent API Call Patterns
The frontend uses THREE different patterns for API calls:
1. `fetchApiJson(path, retries)` - for GET with caching/retry
2. Direct `fetch(apiUrl(path), {method, headers, body})` - for POST/PUT/DELETE
3. `adminFetch(path, token, options)` - for admin authenticated calls

Each has different error handling, timeout, and retry logic.

---

## 2. BACKEND ROUTE REGISTRATION ISSUES

### 2.1 Blueprint URL Prefixes
All blueprints registered with `url_prefix='/api'` in `__init__.py`:

| Blueprint | Prefix | Actual Routes |
|-----------|--------|---------------|
| products_bp | /api | /api/products, /api/products/<id>, /api/admin/products |
| categories_bp | /api | /api/categories, /api/categories/homepage, /api/admin/categories |
| offers_bp | /api | /api/offers, /api/admin/offers |
| deals_bp | /api | /api/deals, /api/admin/deals |
| content_bp | /api | /api/content/hero, /api/admin/content/hero, /api/admin/uploads, /api/uploads/<filename> |
| auth_bp | /api/auth | /api/auth/register, /api/auth/login, /api/auth/me, etc. |
| orders_bp | /api | /api/orders, /api/pos/sales, /api/orders/tracking/<id>, /api/sales |
| mpesa_bp | /api/mpesa | /api/mpesa/stk-push, /api/mpesa/transaction/<id>, /api/mpesa/query-status, /api/mpesa/callback, /api/mpesa/admin/config, /api/mpesa/admin/reconcile |
| loyalty_bp | /api/loyalty | /api/loyalty/overview, /api/loyalty/customers, /api/loyalty/settings, /api/loyalty/adjust, /api/loyalty/redeem, /api/loyalty/earn |
| promotions_bp | /api | /api/promotions, /api/promotions/<id> (admin ops on same routes) |
| settings_bp | /api | /api/settings, /api/admin/settings |
| admin_bp | /api/admin | /api/admin/orders, /api/admin/orders/<id>/status, /api/admin/inventory, /api/admin/sales, /api/admin/reports/* |
| customer_auth_bp | /api/customer | /api/customer/register, /api/customer/login, /api/customer/me, /api/customer/change-pin, /api/customer/logout |
| whatsapp_bp | /api/whatsapp | /api/whatsapp/webhook, /api/whatsapp/messages, /api/whatsapp/send-order |

---

## 3. CRITICAL FRONTEND ↔ BACKEND ROUTE MISMATCHES

### 3.1 Promotions Admin Routes — **BROKEN**
**Frontend (AdminDashboard.tsx:250-253, 386-412):**
```typescript
await adminFetch('admin/promotions', token!)  // → /api/admin/promotions
await adminFetch('admin/promotions/' + id, token!, {method: 'PUT'})  // → /api/admin/promotions/<id>
await adminFetch('admin/promotions/' + id, token!, {method: 'DELETE'})  // → /api/admin/promotions/<id>
```

**Backend (promotions.py):**
```python
promotions_bp = Blueprint('promotions', __name__, url_prefix='/api')
@promotions_bp.get('/promotions')           # → /api/promotions
@promotions_bp.post('/promotions')          # → /api/promotions (checks auth inside)
@promotions_bp.get('/promotions/<id>')      # → /api/promotions/<id>
@promotions_bp.put('/promotions/<id>')      # → /api/promotions/<id> (checks auth inside)
@promotions_bp.delete('/promotions/<id>')   # → /api/promotions/<id> (checks auth inside)
```

**MISMATCH:** Frontend calls `/api/admin/promotions*` but backend only has `/api/promotions*`
**RESULT:** 404 errors for all admin promotion CRUD operations.

---

### 3.2 Categories Admin List Route — **POTENTIALLY BROKEN**
**Frontend (AdminDashboard.tsx:290-293):**
```typescript
await adminFetch('admin/categories', token!)  // → /api/admin/categories
```

**Backend (categories.py):**
```python
categories_bp = Blueprint('categories', __name__, url_prefix='/api')
@categories_bp.route('/admin/categories', methods=['GET', 'POST'])  # → /api/admin/categories
```

**STATUS:** ✅ This matches correctly.

---

### 3.3 Offers Admin Routes — **POTENTIALLY BROKEN**
**Frontend (App.tsx:1104-1109):**
```typescript
fetch(apiUrl('admin/offers'), {headers: {Authorization: `Bearer ${token}`}})
```

**Backend (offers.py):**
```python
offers_bp = Blueprint('offers', __name__, url_prefix='/api')
@offers_bp.route('/admin/offers', methods=['GET', 'POST'])  # → /api/admin/offers
```

**STATUS:** ✅ This matches correctly.

---

### 3.4 Deals Admin Routes — **BROKEN**
**Frontend (AdminDashboard.tsx:260-263, 482-508):**
```typescript
await fetchApiJson('deals')  // → /api/deals (public)
await adminFetch('admin/deals', token!)  // → /api/admin/deals
await adminFetch('admin/deals/' + id, token!, {method: 'PUT'})  // → /api/admin/deals/<id>
await adminFetch('admin/deals/' + id, token!, {method: 'DELETE'})  // → /api/admin/deals/<id>
```

**Backend (deals.py):**
```python
deals_bp = Blueprint('deals', __name__, url_prefix='/api')
@deals_bp.get('/deals')                              # → /api/deals
@deals_bp.route('/admin/deals', methods=['GET','POST'])  # → /api/admin/deals
@deals_bp.route('/admin/deals/<id>', methods=['PUT','DELETE'])  # → /api/admin/deals/<id>
```

**STATUS:** ✅ These match correctly.

---

### 3.5 Hero Content Admin Routes — **WORKS BUT INCONSISTENT**
**Frontend (AdminDashboard.tsx:255-258, 439-464):**
```typescript
await adminFetch('admin/content/hero', token!)  // → /api/admin/content/hero
await adminFetch('admin/content/hero', token!, {method: 'PUT', body: JSON.stringify({...heroForm, id: editingHero.id})})
await adminFetch('admin/content/hero', token!, {method: 'DELETE', body: JSON.stringify({id})})
```

**Backend (content.py):**
```python
content_bp = Blueprint('content', __name__, url_prefix='/api')
@content_bp.route('/admin/content/hero', methods=['GET','POST','PUT','DELETE'])  # → /api/admin/content/hero
```

**STATUS:** ✅ Matches but uses body for PUT/DELETE params instead of URL params.

---

### 3.6 Orders Admin Routes — **INCONSISTENT**
**Frontend (AdminDashboard.tsx:265-268):**
```typescript
await adminFetch('orders', token!)  // → /api/orders (NOT /api/admin/orders!)
```

**Backend has TWO order endpoints:**
- `orders_bp`: `/api/orders` (public, but returns all orders)
- `admin_bp`: `/api/admin/orders` (admin-only)

**Frontend uses the public `/api/orders` with admin token** - works but inconsistent with other admin routes.

---

### 3.7 Loyalty Admin Routes — **WORKS**
**Frontend (AdminDashboard.tsx:270-283):**
```typescript
await adminFetch('loyalty/overview', token!)  // → /api/loyalty/overview
await adminFetch('loyalty/customers?page=...', token!)  // → /api/loyalty/customers
await adminFetch('loyalty/settings', token!)  // → /api/loyalty/settings
await adminFetch('loyalty/adjust', token!, {method: 'POST'})  // → /api/loyalty/adjust
```

**Backend (loyalty.py):**
```python
loyalty_bp = Blueprint('loyalty', __name__, url_prefix='/api/loyalty')
@loyalty_bp.get('/overview')        # → /api/loyalty/overview
@loyalty_bp.get('/customers')       # → /api/loyalty/customers
@loyalty_bp.get('/settings')        # → /api/loyalty/settings
@loyalty_bp.post('/adjust')         # → /api/loyalty/adjust
```

**STATUS:** ✅ Matches correctly.

---

### 3.8 M-Pesa Admin Routes — **BROKEN**
**Frontend (shared.tsx:626-634):**
```typescript
adminMpesaApi: {
  config: {
    get: (token) => adminFetch('admin/mpesa/config', token),  // → /api/admin/mpesa/config
    update: (token, config) => adminFetch('admin/mpesa/config', token, {method: 'PUT'}),
  },
  transactions: (token, page, perPage, status, phone) => adminFetch(`admin/mpesa/transactions?...`, token),  // → /api/admin/mpesa/transactions
  reconcile: (token, checkoutRequestId) => adminFetch('admin/mpesa/reconcile', token, {method: 'POST'}),  // → /api/admin/mpesa/reconcile
}
```

**Backend (mpesa.py):**
```python
mpesa_bp = Blueprint('mpesa', __name__, url_prefix='/api/mpesa')
@mpesa_bp.route('/admin/config', methods=['GET','POST'])  # → /api/mpesa/admin/config
@mpesa_bp.post('/admin/reconcile')  # → /api/mpesa/admin/reconcile
```

**MISMATCH:** Frontend calls `/api/admin/mpesa/*` but backend has `/api/mpesa/admin/*`
**RESULT:** 404 errors for M-Pesa admin config and reconcile.

---

### 3.9 Customer Auth Routes — **WORKS**
**Frontend (shared.tsx:393-453, LoyaltyPage.tsx):**
```typescript
fetch(apiUrl('customer/register'), ...)  // → /api/customer/register
fetch(apiUrl('customer/login'), ...)     // → /api/customer/login
fetch(apiUrl('customer/me'), ...)        // → /api/customer/me
fetch(apiUrl('customer/change-pin'), ...) // → /api/customer/change-pin
fetch(apiUrl('customer/logout'), ...)    // → /api/customer/logout
```

**Backend (customer_auth.py):**
```python
customer_auth_bp = Blueprint('customer_auth', __name__, url_prefix='/api/customer')
@customer_auth_bp.post('/register')     # → /api/customer/register
@customer_auth_bp.post('/login')        # → /api/customer/login
@customer_auth_bp.get('/me')            # → /api/customer/me
@customer_auth_bp.post('/change-pin')   # → /api/customer/change-pin
@customer_auth_bp.post('/logout')       # → /api/customer/logout
```

**STATUS:** ✅ Matches correctly.

---

### 3.10 Loyalty Public Routes — **MISSING ENDPOINT**
**Frontend (LoyaltyPage.tsx:84-95):**
```typescript
const res = await fetchApiJson(`loyalty/transactions?page=${transactionsPage}&per_page=20`, {headers: {Authorization: `Bearer ${loyaltyToken}`}})
```

**Backend (loyalty.py):** NO `/transactions` endpoint exists!
**RESULT:** 404 for customer loyalty transaction history.

---

### 3.11 Loyalty Terms Routes — **MISSING ENDPOINTS**
**Frontend (shared.tsx:522-553):**
```typescript
fetchApiJson('loyalty/terms', 0)  // → /api/loyalty/terms
fetch(apiUrl('loyalty/terms/accept'), ...)  // → /api/loyalty/terms/accept
fetch(apiUrl('loyalty/terms/decline'), ...) // → /api/loyalty/terms/decline
```

**Backend (loyalty.py):** NO `/terms`, `/terms/accept`, `/terms/decline` endpoints exist!
**RESULT:** 404 for loyalty terms functionality.

---

### 3.12 Promotions Public Routes — **WORKS**
**Frontend (shared.tsx:384-390):**
```typescript
fetchPromotions() => fetchApiJson('promotions', 2)  // → /api/promotions
fetchPromotion(promoId) => fetchApiJson(`promotions/${promoId}`, 2)  // → /api/promotions/<id>
```

**Backend (promotions.py):**
```python
@promotions_bp.get('/promotions')        # → /api/promotions
@promotions_bp.get('/promotions/<id>')   # → /api/promotions/<id>
```

**STATUS:** ✅ Matches correctly.

---

### 3.13 Settings Routes — **WORKS**
**Frontend:** Various calls to `adminFetch('admin/settings')` and `fetchApiJson('settings')`
**Backend (settings.py):**
```python
settings_bp = Blueprint('settings', __name__, url_prefix='/api')
@settings_bp.get('/settings')                    # → /api/settings
@settings_bp.route('/admin/settings', methods=['GET','PUT'])  # → /api/admin/settings
```

**STATUS:** ✅ Matches correctly.

---

### 3.14 Upload Routes — **WORKS**
**Frontend (AdminDashboard.tsx:581-592):**
```typescript
fetch(apiUrl('admin/uploads'), {method: 'POST', headers: {Authorization: `Bearer ${token}`}, body: form})
```

**Backend (content.py):**
```python
@content_bp.post('/admin/uploads')  # → /api/admin/uploads
```

**STATUS:** ✅ Matches correctly.

---

### 3.15 CategoryShopPage Products Route — **WORKS**
**Frontend (CategoryShopPage.tsx:59-61):**
```typescript
fetchApiJson<{ products?: Product[] }>('products', 2)  // → /api/products
fetchApiJson<{ categories?: HomepageCategory[] }>('categories', 2)  // → /api/categories
```

**Backend:**
- `/api/products` ✅
- `/api/categories` ✅ (returns all active categories)

**STATUS:** ✅ Matches correctly.

---

## 4. CORS CONFIGURATION ISSUES

### 4.1 Duplicate CORS Configuration (backend/app/__init__.py:269-296)
```python
cors_origins = ['https://pazurifish.com', 'https://www.pazurifish.com']
if app.debug or os.getenv('FLASK_ENV') == 'development':
    cors_origins.extend(['http://localhost:5173', ...])

cors_resources = {r'/api/*': {
    'origins': cors_origins,
    'methods': ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
    'allow_headers': ['Content-Type', 'Authorization', 'Accept'],
    'supports_credentials': False,
    'max_age': 86400,
}}
CORS(
    app,
    resources=cors_resources,
    methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
    allow_headers=['Content-Type', 'Authorization', 'Accept'],
    supports_credentials=False,
    max_age=86400,
)
```

**Issues:**
1. **Duplicate configuration** - `cors_resources` passed to `CORS()` AND same params passed again as kwargs
2. **OPTIONS handling** - The `before_request` guard in `admin.py` allows OPTIONS but the CORS config may not properly handle preflight for all routes
3. **Credentials** - `supports_credentials=False` but frontend doesn't send cookies anyway

---

## 5. DEVELOPMENT vs PRODUCTION URL MISMATCH

### 5.1 Vite Dev Proxy (vite.config.ts)
```typescript
proxy: {
  '/api': {
    target: 'http://127.0.0.1:5000',
    changeOrigin: true,
    secure: false,
  },
}
```

**Problem:** Frontend calls `/api/products` → proxied to `http://127.0.0.1:5000/api/products` ✅
But `apiUrl('products')` in development returns `/products` (since API_BASE_URL is empty) → **NOT PROXIED!**

**Fix needed:** In development, `apiUrl()` should return `/api/...` paths to go through the proxy.

---

## 6. SUMMARY OF CRITICAL FIXES NEEDED

| # | Issue | Severity | Fix Required |
|---|-------|----------|--------------|
| 1 | Promotions admin routes mismatch | CRITICAL | Backend: Add `/admin/promotions` routes OR Frontend: Use `/api/promotions` |
| 2 | M-Pesa admin routes mismatch | CRITICAL | Backend: Change `/api/mpesa/admin/*` to `/api/admin/mpesa/*` OR Frontend: Use `/api/mpesa/admin/*` |
| 3 | Loyalty transactions endpoint missing | HIGH | Backend: Add `/api/loyalty/transactions` endpoint |
| 4 | Loyalty terms endpoints missing | HIGH | Backend: Add `/api/loyalty/terms`, `/accept`, `/decline` |
| 5 | Development API URL broken | HIGH | Frontend: Fix `apiUrl()` to use `/api` prefix in dev |
| 6 | Duplicate CORS config | MEDIUM | Backend: Clean up CORS configuration |
| 7 | Inconsistent admin orders endpoint | LOW | Frontend: Use `/api/admin/orders` consistently |
| 8 | Three different API call patterns | MEDIUM | Frontend: Unify into single API client |

---

## 7. RECOMMENDED ARCHITECTURE

### Frontend: Single API Client
Create `/frontend/src/lib/api.ts` with:
- Single `API_BASE_URL` resolution (handles dev/prod correctly)
- Unified `request()` method with retry, timeout, error handling
- Typed methods for each endpoint
- Automatic auth header injection

### Backend: Consistent Route Structure
- All public API: `/api/*`
- All admin API: `/api/admin/*`
- All customer API: `/api/customer/*`
- All mpesa API: `/api/mpesa/*`
- All loyalty API: `/api/loyalty/*`

### CORS: Single Clean Configuration
```python
CORS(app, resources={
    r'/api/*': {
        'origins': ALLOWED_ORIGINS,
        'methods': ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
        'allow_headers': ['Content-Type', 'Authorization', 'Accept', 'X-Requested-With'],
        'supports_credentials': False,
        'max_age': 86400,
    }
})
```

---

## 8. FILES TO REWRITE

### Frontend (Complete Reconstruction)
1. `/frontend/src/storefront/shared.tsx` - Replace API utilities with new unified client
2. `/frontend/src/lib/api.ts` - NEW: Centralized API client
3. Update all components to use new API client

### Backend (Targeted Fixes)
1. `/backend/pazurifishcom/backend/app/__init__.py` - Fix CORS, ensure consistent blueprint registration
2. `/backend/pazurifishcom/backend/app/routes/promotions.py` - Add `/admin/promotions` routes
3. `/backend/pazurifishcom/backend/app/routes/mpesa.py` - Change admin routes to `/admin/mpesa/*`
4. `/backend/pazurifishcom/backend/app/routes/loyalty.py` - Add missing endpoints
5. `/backend/pazurifishcom/backend/app/routes/admin.py` - Ensure `/admin/orders` exists and is used