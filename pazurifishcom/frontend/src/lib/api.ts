import type { Product, Category, Offer, HeroContent, HomepageCategory, Deal, Promotion, CartItem, LoyaltyAccount, LoyaltyRedemption, LoyaltySettings, LoyaltyTransaction, LoyaltyTerms, MpesaTransaction, MpesaConfig, Order, DeliveryZone, DeliveryDestination, WalletAccount, WalletTransaction, RechargeRequest, BusinessHoursStatus } from '../storefront/shared'
import { normalizeKenyanPhone } from './phone'

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL
  || ''
).replace(/\/+$/, '')

const resourceCache = new Map<string, { expiresAt: number; request: Promise<unknown> }>()
const RESOURCE_CACHE_MS = 30_000

function buildUrl(path: string): string {
  const base = API_BASE_URL
  const p = path.replace(/^\//, '')
  return base ? `${base}/${p}` : `/api/${p}`
}

function isFormData(body: unknown): body is FormData {
  return typeof FormData !== 'undefined' && body instanceof FormData
}

function normalizeHeaders(headers?: HeadersInit): Record<string, string> {
  const normalized: Record<string, string> = {}
  if (headers instanceof Headers) {
    headers.forEach((value, name) => { normalized[name] = value })
  } else if (Array.isArray(headers)) {
    headers.forEach(([name, value]) => { normalized[name] = value })
  } else if (headers) {
    Object.assign(normalized, headers)
  }
  return normalized
}

function clearApiCache() {
  resourceCache.clear()
}

interface RequestOptions extends RequestInit {
  timeout?: number
  retries?: number
  skipCache?: boolean
}

export type AdminBusinessResetRun = {
  id: string
  status: string
  inventory_reset: boolean
  backup_sha256: string | null
  row_counts: Record<string, number>
  deleted_counts: Record<string, number>
  failure_message: string
  created_at: string | null
  prepared_at: string | null
  completed_at: string | null
  confirmation_phrase: string | null
}

export type AdminOverviewReport = {
  baseline_at: string
  generated_at: string
  currency: 'KES'
  total_revenue: number
  total_sales: number
  confirmed_revenue?: number
  completed_sales_count?: number
  completed_sales_total?: number
  partially_paid_online_orders?: number
  total_orders: number
  total_products_sold: number
  total_customers: number
  pending_orders: number
  completed_orders: number
  cancelled_orders: number
  average_order_value: number
  daily_revenue: number
  weekly_revenue: number
  monthly_revenue: number
  sales_growth_percent: number
  recent_activity: Array<{
    order_number: string
    status: string
    note: string
    created_at: string | null
  }>
  recent_orders: Array<{
    order_number: string
    customer_name: string
    total: number
    order_status: string
    payment_status: string
    created_at: string | null
  }>
  sales_chart: Array<{ date: string; revenue: number }>
  top_selling_products: Array<{ product_name: string; quantity_sold: number }>
}

export type AdminPushDevice = {
  id: number
  device_label: string
  created_at: string | null
  last_used_at?: string | null
}

export type OrderNotificationDelivery = {
  id: number
  channel: string
  order_number: string
  created_at: string | null
  recipient: string
  status: 'pending' | 'sent' | 'failed'
  error_message: string
  attempt_count: number
  sent_at: string | null
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public payload?: unknown
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export function isUnauthorizedError(error: unknown): error is ApiError {
  return error instanceof ApiError && error.status === 401
}

export function handleUnauthorizedError(navigate: (path: string) => void) {
  localStorage.removeItem('pazuri-admin-token')
  clearApiCache()
  navigate('/admin/login')
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { timeout = 10000, retries, headers, skipCache = false, ...fetchOptions } = options
  const url = buildUrl(path)
  const requestHeaders = normalizeHeaders(headers)
  const isMultipart = isFormData(fetchOptions.body)
  const hasContentType = Object.keys(requestHeaders).some((name) => name.toLowerCase() === 'content-type')
  if (isMultipart) {
    Object.keys(requestHeaders)
      .filter((name) => name.toLowerCase() === 'content-type')
      .forEach((name) => { delete requestHeaders[name] })
  } else if (fetchOptions.body != null && !hasContentType) {
    requestHeaders['Content-Type'] = 'application/json'
  }

  // Check cache for GET requests
  const isGet = !fetchOptions.method || fetchOptions.method === 'GET'
  const maxRetries = retries ?? (isGet ? 1 : 0)
  const isAuthenticatedRequest = Object.keys(requestHeaders).some((name) => name.toLowerCase() === 'authorization')
  const cacheableGet = isGet && !skipCache && !isAuthenticatedRequest
  if (cacheableGet) {
    const cached = resourceCache.get(url)
    if (cached && cached.expiresAt > Date.now()) return cached.request as Promise<T>
  }

  const doRequest = (async () => {
    let lastError: Error | null = null

    for (let attempt = 0; attempt <= maxRetries; attempt++) {
      let shouldRetry = true
      try {
        const controller = new AbortController()
        const timeoutId = setTimeout(() => controller.abort(), timeout)

        const response = await fetch(url, {
          ...fetchOptions,
          headers: requestHeaders,
          signal: controller.signal,
        })

        clearTimeout(timeoutId)

        if (!response.ok) {
          shouldRetry = response.status === 429 || response.status >= 500
          const contentType = response.headers.get('content-type') || ''
          const payload = (!contentType || contentType.includes('application/json'))
            ? await response.json().catch(() => undefined)
            : undefined
          const message = payload && typeof payload === 'object' && 'error' in payload && typeof payload.error === 'string'
            ? payload.error
            : `Request failed (${response.status})`
          throw new ApiError(message, response.status, payload)
        }

        if (!isGet) clearApiCache()
        const contentType = response.headers.get('content-type') || ''
        if (contentType && !contentType.includes('application/json')) {
          shouldRetry = false
          throw new ApiError(`Non-JSON response for ${path}`, response.status)
        }

        return await response.json() as T
      } catch (error) {
        lastError = error instanceof Error ? error : new Error('Unknown error')
        if (shouldRetry && attempt < maxRetries) {
          await new Promise(resolve => setTimeout(resolve, 500 * (attempt + 1)))
        } else {
          break
        }
      }
    }

    throw lastError
  })()

  // Cache GET requests
  if (cacheableGet) {
    const entry = { expiresAt: Date.now() + RESOURCE_CACHE_MS, request: doRequest }
    resourceCache.set(url, entry)
    void doRequest.catch(() => {
      if (resourceCache.get(url) === entry) resourceCache.delete(url)
    })
  }

  return doRequest
}

function getAuthHeaders(token: string): HeadersInit {
  return { Authorization: `Bearer ${token}` }
}

export const api = {
  get: <T>(path: string, options?: RequestOptions) => request<T>(path, { ...options, method: 'GET' }),
  post: <T>(path: string, body: unknown, options?: RequestOptions) => request<T>(path, { ...options, method: 'POST', body: isFormData(body) ? body : JSON.stringify(body) }),
  put: <T>(path: string, body: unknown, options?: RequestOptions) => request<T>(path, { ...options, method: 'PUT', body: isFormData(body) ? body : JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown, options?: RequestOptions) => request<T>(path, { ...options, method: 'PATCH', body: isFormData(body) ? body : JSON.stringify(body) }),
  delete: <T>(path: string, options?: RequestOptions) => request<T>(path, { ...options, method: 'DELETE' }),
}

export const publicApi = {
  blog: {
    list: (params?: { category?: string; search?: string }) => {
      const search = new URLSearchParams()
      if (params?.category) search.set('category', params.category)
      if (params?.search) search.set('search', params.search)
      const query = search.toString()
      return api.get<{ articles: any[]; total: number }>(`blog${query ? `?${query}` : ''}`)
    },
    get: (slug: string) => api.get<{ article: any; related: any[] }>(`blog/${encodeURIComponent(slug)}`),
  },
  products: {
    list: (params?: { page?: number; per_page?: number; category?: string; category_id?: number; search?: string }) => {
      const search = new URLSearchParams()
      if (params?.page) search.set('page', String(params.page))
      if (params?.per_page) search.set('per_page', String(params.per_page))
      if (params?.category) search.set('category', params.category)
      if (params?.category_id) search.set('category_id', String(params.category_id))
      if (params?.search) search.set('search', params.search)
      const query = search.toString()
      return api.get<{ products: Product[]; total: number; pages: number; page: number; per_page: number }>(`products${query ? `?${query}` : ''}`, { retries: 2 })
    },
    get: (id: number) => api.get<{ product: Product }>(`products/${id}`, { retries: 2 }),
  },
  categories: {
    list: () => api.get<{ categories: HomepageCategory[] }>('categories', { retries: 2 }),
    homepage: () => api.get<{ categories: HomepageCategory[] }>('categories/homepage', { retries: 2 }),
  },
  offers: {
    list: () => api.get<{ offers: Offer[] }>('offers', { retries: 2 }),
  },
  deals: {
    list: () => api.get<{ deals: Deal[] }>('deals', { retries: 0, skipCache: true, cache: 'no-store' }),
  },
  promotions: {
    list: (params?: { page?: number; per_page?: number; featured?: boolean; active?: boolean }) => {
      const search = new URLSearchParams()
      if (params?.page) search.set('page', String(params.page))
      if (params?.per_page) search.set('per_page', String(params.per_page))
      if (params?.featured) search.set('featured', 'true')
      if (params?.active !== undefined) search.set('active', String(params.active))
      const query = search.toString()
      return api.get<{ promotions: Promotion[]; total: number; pages: number; page: number; per_page: number }>(`promotions${query ? `?${query}` : ''}`, { retries: 2 })
    },
    get: (id: number) => api.get<{ promotion: Promotion }>(`promotions/${id}`, { retries: 2 }),
  },
  hero: {
    get: () => api.get<{ hero: HeroContent; slides: HeroContent[] }>('content/hero', { retries: 2 }),
  },
  delivery: {
    zones: () => api.get<{ zones: DeliveryZone[] }>('delivery/zones', { retries: 2 }),
    destinations: (params?: { zone_id?: number; q?: string }) => {
      const search = new URLSearchParams()
      if (params?.zone_id !== undefined) search.set('zone_id', String(params.zone_id))
      if (params?.q) search.set('q', params.q)
      const query = search.toString()
      return api.get<{ destinations: DeliveryDestination[] }>(`delivery/destinations${query ? `?${query}` : ''}`, { retries: 2 })
    },
    price: (params?: { destination_id?: number; zone_id?: number }) => {
      const search = new URLSearchParams()
      if (params?.destination_id !== undefined) search.set('destination_id', String(params.destination_id))
      if (params?.zone_id !== undefined) search.set('zone_id', String(params.zone_id))
      const query = search.toString()
      return api.get<{
        zone_id: number
        zone_name: string
        fee_kes: number
        dispatch_hub: string
        destination_id: number | null
        destination_name: string | null
        destination_type: string | null
        destination_address: string | null
      }>(`delivery/price${query ? `?${query}` : ''}`, { retries: 2 })
    },
    search: (query: string, limit?: number) =>
      api.get<{
        suggestions: Array<{
          place_id: string
          display_name: string
          latitude: number
          longitude: number
          address_type: string
          importance: number
        }>
      }>(`delivery/search?q=${encodeURIComponent(query)}${limit ? `&limit=${limit}` : ''}`, { retries: 1 }),
    calculate: (data: {
      latitude: number
      longitude: number
      destination_name?: string
      destination_address?: string
    }) =>
      api.post<{
        success: boolean
        distance_km: number
        distance_miles: number
        zone_number: number
        delivery_fee: number
        currency: string
        within_max_radius: boolean
        shop_coordinates: { latitude: number; longitude: number; address: string }
        error?: string | null
        max_radius_miles?: number
        destination_name?: string
        destination_address?: string
      }>('delivery/calculate', data),
    circularZones: () =>
      api.get<{
        shop_coordinates: { latitude: number; longitude: number; address: string }
        zone_boundaries: Array<{ zone: number; inner_radius_miles: number; outer_radius_miles: number; fee: number }>
        config: { interval_miles: number; price_per_interval: number; max_radius_miles: number }
      }>('delivery/zones/circular', { retries: 2 }),
    shopCoordinates: () =>
      api.get<{ latitude: number; longitude: number; address: string }>('delivery/shop-coordinates', { retries: 2 }),
  },
  orders: {
    create: (data: { idempotency_key: string; session_id: string; privacy_acknowledged: boolean; use_prepaid_balance?: boolean; items: Array<{ product_id: number; quantity: number; variation_id?: number }>; delivery_area?: string; delivery_zone?: string; latitude?: number | null; longitude?: number | null; destination_name?: string; destination_type?: string; destination_address?: string; additional_location_details?: string; building_location_details?: string; dispatch_hub?: string; destination_id?: number | null; customer: { name: string; phone: string; email?: string; address?: string; location?: string; instructions?: string; building_location_details?: string }; loyalty_points?: number }, loyaltyToken?: string) =>
      api.post<{ order: Order }>('orders', data, loyaltyToken ? { headers: getAuthHeaders(loyaltyToken) } : undefined),
    createPosSale: (data: { items: Array<{ product_id: number; quantity: number }>; payment_method?: string; discount?: number }, token: string) =>
      api.post<{ sale: { receipt_number: string; subtotal: number; discount: number; total: number; payment_method: string; created_at: string; items: Array<{ product_name: string; quantity: number; unit_price: number; total_price: number }> } }>(
        'pos/sales', data, { headers: getAuthHeaders(token) },
      ),
    track: (trackingNumber: string) => api.get<{ order: Order }>(`orders/tracking/${encodeURIComponent(trackingNumber)}`),
  },
  payments: {
    initiate: (orderId: number, phone: string) =>
      api.post<{
        payment: { id: number; provider_payment_id?: string; internal_status: string; provider_status?: string }
        order_payment_status: string
        message?: string
      }>('payments/sumspay/initiate', { order_id: orderId, phone }),
    status: (orderId: number, phone: string) =>
      api.get<Order>(`payments/sumspay/orders/${orderId}/status?phone=${encodeURIComponent(phone)}`),
  },
  settings: {
    get: () => api.get<{ settings: Record<string, string> }>('settings'),
  },
  businessHours: {
    status: () => api.get<{ business_hours: BusinessHoursStatus }>('business-hours', { retries: 0, skipCache: true }),
  },
}

export const authApi = {
  login: (email: string, password: string) =>
    api.post<{ message: string; token: string; user: { id: number; email: string; full_name: string; role: string } }>('auth/login', { email, password }),
  register: (name: string, email: string, password: string) =>
    api.post<{ message: string }>('auth/register', { full_name: name, email, password }),
  logout: (token: string) =>
    api.post<{ message: string }>('auth/logout', {}, { headers: getAuthHeaders(token) }),
  me: (token: string) =>
    api.get<{ user: { id: number; email: string; full_name: string; role: string } }>('auth/me', { headers: getAuthHeaders(token) }),
  changePassword: (token: string, currentPassword: string, newPassword: string) =>
    api.post<{ message: string }>('auth/password', { current_password: currentPassword, new_password: newPassword }, { headers: getAuthHeaders(token) }),
}

export const customerApi = {
  register: (fullName: string, phone: string, pin: string, confirmPin: string, sessionId: string, privacyAccepted: boolean, email = '') => {
    const normalizedPhone = normalizeKenyanPhone(phone)
    if (!normalizedPhone) throw new Error('Enter a valid Kenyan mobile number.')
    return api.post<{ token: string; customer: any; loyalty: LoyaltyAccount | null }>('customer/register', {
      full_name: fullName,
      phone: normalizedPhone,
      email,
      pin,
      confirm_pin: confirmPin,
      session_id: sessionId,
      privacy_accepted: privacyAccepted,
    })
  },
  login: (phone: string, pin: string) =>
    (() => {
      const normalizedPhone = normalizeKenyanPhone(phone)
      if (!normalizedPhone) throw new Error('Enter a valid Kenyan mobile number.')
      return api.post<{ token: string; customer: any; loyalty: LoyaltyAccount | null }>('customer/login', { phone: normalizedPhone, pin })
    })(),
  me: (token: string) =>
    api.get<{ customer: any; loyalty: LoyaltyAccount | null }>('customer/me', { headers: getAuthHeaders(token) }),
  orders: (token: string) =>
    api.get<{ orders: Order[] }>('customer/orders', { headers: getAuthHeaders(token), skipCache: true }),
  changePin: (token: string, currentPin: string, newPin: string, confirmPin: string) =>
    api.post<{ message: string }>('customer/change-pin', { current_pin: currentPin, new_pin: newPin, confirm_pin: confirmPin }, { headers: getAuthHeaders(token) }),
  logout: (token: string) =>
    api.post<{ message: string }>('customer/logout', {}, { headers: getAuthHeaders(token) }),
}

export const walletApi = {
  getBalance: (token: string) =>
    api.get<{ wallet: WalletAccount }>('wallet/balance', { headers: getAuthHeaders(token) }),
  getTransactions: (token: string, page = 1, perPage = 20) =>
    api.get<{ transactions: WalletTransaction[]; total: number; pages: number; page: number; per_page: number }>(`wallet/transactions?page=${page}&per_page=${perPage}`, { headers: getAuthHeaders(token) }),
  createRechargeRequest: (token: string, data: { amount: number; payment_reference: string; payment_method?: string }) =>
    api.post<{ recharge: RechargeRequest }>('wallet/recharge/request', data, { headers: getAuthHeaders(token) }),
  getRechargeHistory: (token: string, page = 1, perPage = 20) =>
    api.get<{ recharges: RechargeRequest[]; total: number; pages: number; page: number; per_page: number }>(`wallet/recharge/history?page=${page}&per_page=${perPage}`, { headers: getAuthHeaders(token) }),
  deduct: (token: string, data: { order_id: number; amount: number }) =>
    api.post<{ wallet: WalletAccount; transaction: WalletTransaction; points_earned: number }>('wallet/deduct', data, { headers: getAuthHeaders(token) }),
}

export const loyaltyApi = {
  overview: () => api.get<{ overview: any; settings: LoyaltySettings }>('loyalty/overview'),
  settings: {
    get: () => api.get<{ settings: LoyaltySettings }>('loyalty/settings'),
    update: (token: string, settings: Partial<LoyaltySettings>) =>
      api.put<{ settings: LoyaltySettings }>('loyalty/settings', settings, { headers: getAuthHeaders(token) }),
  },
  customers: (params: { page: number; per_page: number; search: string }, token: string) =>
    api.get<{ customers: LoyaltyAccount[]; total: number; pages: number; page: number; per_page: number }>(
      `loyalty/customers?page=${params.page}&per_page=${params.per_page}&search=${encodeURIComponent(params.search)}`,
      { headers: getAuthHeaders(token) }
    ),
  customerDetail: (token: string, accountId: number) =>
    api.get<{ account: LoyaltyAccount; transactions: LoyaltyTransaction[]; orders: Order[]; redemptions: LoyaltyRedemption[] }>(
      `loyalty/customers/${accountId}`,
      { headers: getAuthHeaders(token) }
    ),
  adjust: (token: string, accountId: number, points: number, reason: string, type = 'adjustment') =>
    api.post<{ account: LoyaltyAccount; transaction: LoyaltyTransaction }>('loyalty/adjust', { account_id: accountId, points, reason, type }, { headers: getAuthHeaders(token) }),
  redeem: (token: string, points: number, orderId: number) =>
    api.post<{ account: LoyaltyAccount; transaction: LoyaltyTransaction; redemption: LoyaltyRedemption; monetary_value: number }>('loyalty/redeem', { points, order_id: orderId }, { headers: getAuthHeaders(token) }),
  earn: (token: string, accountId: number, points: number, orderId?: number, orderAmount = 0) =>
    api.post<{ account: LoyaltyAccount; transaction: LoyaltyTransaction }>('loyalty/earn', { account_id: accountId, points, order_id: orderId, order_amount: orderAmount }, { headers: getAuthHeaders(token) }),
  transactions: (token: string, page = 1, perPage = 20) =>
    api.get<{ transactions: LoyaltyTransaction[]; total: number; pages: number; page: number; per_page: number }>(`loyalty/transactions?page=${page}&per_page=${perPage}`, { headers: getAuthHeaders(token) }),
  terms: {
    get: () => api.get<{ terms: LoyaltyTerms }>('loyalty/terms', { retries: 0 }),
    accept: (token: string, termsVersion: string) =>
      api.post<{ message: string; consent: any; account: LoyaltyAccount }>('loyalty/terms/accept', { terms_version: termsVersion }, { headers: getAuthHeaders(token) }),
    decline: (token: string, termsVersion: string) =>
      api.post<{ message: string; consent: any; account: LoyaltyAccount }>('loyalty/terms/decline', { terms_version: termsVersion }, { headers: getAuthHeaders(token) }),
  },
}

export const adminApi = {
  blog: {
    list: (token: string) => api.get<{ articles: any[]; total: number }>('admin/blog', { headers: getAuthHeaders(token) }),
    create: (token: string, data: any) => api.post<{ article: any }>('admin/blog', data, { headers: getAuthHeaders(token) }),
    update: (token: string, id: number, data: any) => api.put<{ article: any }>(`admin/blog/${id}`, data, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; id: number }>(`admin/blog/${id}`, { headers: getAuthHeaders(token) }),
    upload: async (token: string, file: File) => {
      const form = new FormData()
      form.append('file', file)
      const response = await fetch(buildUrl('admin/blog/upload'), {
        method: 'POST',
        headers: getAuthHeaders(token),
        body: form,
      })
      const payload = await response.json().catch(() => undefined)
      if (!response.ok) throw new ApiError(
        payload && typeof payload === 'object' && 'error' in payload && typeof payload.error === 'string' ? payload.error : 'Image upload failed',
        response.status,
        payload,
      )
      return payload as { url: string; public_id: string; width: number; height: number; format: string }
    },
  },
  products: {
    list: (token: string) => api.get<{ products: Product[] }>('admin/products', { headers: getAuthHeaders(token), skipCache: true }),
    nextSku: (token: string) => api.get<{ sku: string }>('admin/products/next-sku', { headers: getAuthHeaders(token), skipCache: true }),
    create: (token: string, data: Partial<Product> | FormData) => api.post<{ product: Product }>('admin/products', data, { headers: getAuthHeaders(token), timeout: 120000 }),
    update: (token: string, id: number, data: Partial<Product> | FormData) => api.put<{ product: Product }>(`admin/products/${id}`, data, { headers: getAuthHeaders(token), timeout: 120000 }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; id: number }>(`admin/products/${id}`, { headers: getAuthHeaders(token) }),
    bulkDelete: (token: string, productIds: number[], confirmation: string) =>
      api.post<{ deleted_count: number; deleted_ids: number[]; skipped_ids?: number[]; failed?: Array<{ id: number; reason: string }>; media_cleanup: { queued: number; completed: number; pending: number } }>(
        'admin/products/bulk-delete',
        { product_ids: productIds, confirmation },
        { headers: getAuthHeaders(token), timeout: 120000 },
      ),
    clearAll: (token: string, confirmation: string) =>
      api.post<{ deleted_count: number; deleted_ids: number[]; skipped_ids?: number[]; failed?: Array<{ id: number; reason: string }>; media_cleanup: { queued: number; completed: number; pending: number }; message?: string }>(
        'admin/products/clear-all',
        { confirmation },
        { headers: getAuthHeaders(token), timeout: 120000 },
      ),
    retryMediaCleanup: (token: string) =>
      api.post<{ completed: number; pending: number }>(
        'admin/products/media-cleanup/retry',
        {},
        { headers: getAuthHeaders(token), timeout: 60000 },
      ),
  },
  businessReset: {
    prepare: (token: string, requestId: string, inventoryReset: boolean) =>
      api.post<{ run: AdminBusinessResetRun }>(
        'admin/business-reset/prepare',
        { request_id: requestId, inventory_reset: inventoryReset },
        { headers: getAuthHeaders(token), timeout: 300000 },
      ),
    get: (token: string, runId: string) =>
      api.get<{ run: AdminBusinessResetRun }>(
        `admin/business-reset/${encodeURIComponent(runId)}`,
        { headers: getAuthHeaders(token), skipCache: true },
      ),
    execute: (token: string, runId: string, confirmation: string) =>
      api.post<{ run: AdminBusinessResetRun; already_completed?: boolean }>(
        `admin/business-reset/${encodeURIComponent(runId)}/execute`,
        { confirmation },
        { headers: getAuthHeaders(token), timeout: 300000 },
      ),
    downloadBackup: async (token: string, runId: string): Promise<Blob> => {
      const response = await fetch(buildUrl(`admin/business-reset/${encodeURIComponent(runId)}/backup`), {
        headers: getAuthHeaders(token),
        cache: 'no-store',
      })
      if (!response.ok) {
        const payload = await response.json().catch(() => undefined)
        const message = payload && typeof payload === 'object' && 'error' in payload && typeof payload.error === 'string'
          ? payload.error
          : 'Unable to download the verified backup.'
        throw new ApiError(message, response.status, payload)
      }
      return response.blob()
    },
  },
  categories: {
    list: (token: string) => api.get<{ categories: HomepageCategory[] }>('admin/categories', { headers: getAuthHeaders(token), skipCache: true }),
    create: (token: string, data: { name: string; description?: string; image_url?: string; display_order?: number; is_active?: boolean; show_on_homepage?: boolean }) =>
      api.post<{ category: HomepageCategory }>('admin/categories', data, { headers: getAuthHeaders(token) }),
    update: (token: string, id: number, data: Partial<{ name: string; description: string; image_url: string; display_order: number; is_active: boolean; show_on_homepage: boolean }>) =>
      api.put<{ category: HomepageCategory }>(`admin/categories/${id}`, data, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number, options?: { confirmation?: string; reassign_to?: number }) =>
      api.delete<{ deleted: boolean; id: number }>(`admin/categories/${id}`, { headers: getAuthHeaders(token), body: JSON.stringify(options) }),
    clearAll: (token: string, confirmation: string) =>
      api.post<{ deleted_count: number; deleted_ids: number[]; message?: string }>(
        'admin/categories/clear-all',
        { confirmation },
        { headers: getAuthHeaders(token), timeout: 60000 },
      ),
  },
  offers: {
    list: (token: string) => api.get<{ offers: Offer[] }>('admin/offers', { headers: getAuthHeaders(token), skipCache: true }),
    create: (token: string, data: Partial<Offer>) => api.post<{ offer: Offer }>('admin/offers', data, { headers: getAuthHeaders(token) }),
    update: (token: string, id: number, data: Partial<Offer>) => api.put<{ offer: Offer }>(`admin/offers/${id}`, data, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; id: number }>(`admin/offers/${id}`, { headers: getAuthHeaders(token) }),
  },
  promotions: {
    list: (token: string, params?: { page?: number; per_page?: number }) => {
      const search = new URLSearchParams()
      if (params?.page) search.set('page', String(params.page))
      if (params?.per_page) search.set('per_page', String(params.per_page))
      const query = search.toString()
      return api.get<{ promotions: Promotion[]; total: number; pages: number; page: number; per_page: number }>(`admin/promotions${query ? `?${query}` : ''}`, { headers: getAuthHeaders(token) })
    },
    create: (token: string, data: Partial<Promotion>) => api.post<{ promotion: Promotion }>('admin/promotions', data, { headers: getAuthHeaders(token) }),
    update: (token: string, id: number, data: Partial<Promotion>) => api.put<{ promotion: Promotion }>(`admin/promotions/${id}`, data, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; id: number }>(`admin/promotions/${id}`, { headers: getAuthHeaders(token) }),
  },
  hero: {
    list: (token: string) => api.get<{ slides: HeroContent[] }>('admin/content/hero', { headers: getAuthHeaders(token), skipCache: true }),
    create: (token: string, data: Partial<HeroContent>) => api.post<{ slide: HeroContent }>('admin/content/hero', data, { headers: getAuthHeaders(token) }),
    update: (token: string, id: number, data: Partial<HeroContent>) => api.put<{ slide: HeroContent }>('admin/content/hero', { ...data, id }, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; id: number }>('admin/content/hero', { headers: getAuthHeaders(token), body: JSON.stringify({ id }) }),
    clearAll: (token: string, confirmation: string) =>
      api.post<{ deleted_count: number; deleted_ids: number[]; message?: string }>(
        'admin/content/hero/clear-all',
        { confirmation },
        { headers: getAuthHeaders(token), timeout: 60000 },
      ),
  },
  deals: {
    list: (token: string) => api.get<{ deals: Deal[] }>('deals', { retries: 0, skipCache: true, cache: 'no-store' }),
    adminList: (token: string) => api.get<{ deals: Deal[] }>('admin/deals', { headers: getAuthHeaders(token), skipCache: true }),
    create: (token: string, data: Partial<Deal>) => api.post<{ deal: Deal }>('admin/deals', data, { headers: getAuthHeaders(token) }),
    update: (token: string, id: number, data: Partial<Deal>) => api.put<{ deal: Deal }>(`admin/deals/${id}`, data, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; id: number }>(`admin/deals/${id}`, { headers: getAuthHeaders(token) }),
  },
  orders: {
    list: (token: string) => api.get<{ orders: Order[] }>('orders', { headers: getAuthHeaders(token), skipCache: true }),
    adminList: (token: string) => api.get<{ orders: Order[] }>('admin/orders', { headers: getAuthHeaders(token), skipCache: true }),
    latest: (token: string, afterId?: number) => api.get<{ latestOrderId: number | null; newOrdersCount: number }>(
      `orders/latest${afterId === undefined ? '' : `?after_id=${encodeURIComponent(String(afterId))}`}`,
      { headers: getAuthHeaders(token), retries: 0, skipCache: true },
    ),
    updateStatus: (token: string, id: number, status: string, whatsappStatus?: string, note?: string) =>
      api.put<{ order: Order }>(`admin/orders/${id}/status`, { status, whatsapp_status: whatsappStatus, note }, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; order: Order }>(`admin/orders/${id}`, { headers: getAuthHeaders(token) }),
  },
  notifications: {
    settings: (token: string) => api.get<{ enabled: boolean; vapid_configured: boolean }>(
      'admin/notifications/settings', { headers: getAuthHeaders(token), skipCache: true },
    ),
    updateSettings: (token: string, enabled: boolean) =>
      api.put<{ enabled: boolean }>('admin/notifications/settings', { enabled }, { headers: getAuthHeaders(token) }),
    publicKey: (token: string) =>
      api.get<{ public_key: string }>('admin/notifications/vapid-public-key', { headers: getAuthHeaders(token), skipCache: true }),
    devices: (token: string) =>
      api.get<{ devices: AdminPushDevice[] }>('admin/notifications/devices', { headers: getAuthHeaders(token), skipCache: true }),
    registerDevice: (token: string, subscription: PushSubscriptionJSON, deviceLabel: string) =>
      api.post<{ device: AdminPushDevice }>(
        'admin/notifications/devices',
        { subscription, device_label: deviceLabel },
        { headers: getAuthHeaders(token) },
      ),
    removeDevice: (token: string, id: number) =>
      api.delete<{ deleted: boolean; id: number }>(`admin/notifications/devices/${id}`, { headers: getAuthHeaders(token) }),
    test: (token: string) =>
      api.post<{ sent: number; failures: Array<{ device_id: number; error: string }> }>(
        'admin/notifications/test', {}, { headers: getAuthHeaders(token) },
      ),
    history: (token: string) =>
      api.get<{ deliveries: OrderNotificationDelivery[] }>('admin/notifications/history?limit=50', { headers: getAuthHeaders(token), skipCache: true }),
    retry: (token: string, id: number) =>
      api.post<{ delivery_id: number; status: string }>(`admin/notifications/history/${id}/retry`, {}, { headers: getAuthHeaders(token) }),
  },
  inventory: {
    list: (token: string) => api.get<{ products: Product[] }>('admin/inventory', { headers: getAuthHeaders(token) }),
    adjust: (token: string, productId: number, quantityChange: number, reason: string) =>
      api.post<{ product: Product; movement: any }>('admin/inventory/adjustments', { product_id: productId, quantity_change: quantityChange, reason }, { headers: getAuthHeaders(token) }),
    movements: (token: string) => api.get<{ movements: any[] }>('admin/inventory/movements', { headers: getAuthHeaders(token) }),
    lowStock: (token: string) => api.get<{ products: Product[] }>('admin/inventory/low-stock', { headers: getAuthHeaders(token) }),
  },
  sales: {
    list: (token: string) => api.get<{ sales: any[] }>('admin/sales', { headers: getAuthHeaders(token) }),
  },
  reports: {
    sales: (token: string) => api.get<{ report: any }>('admin/reports/sales', { headers: getAuthHeaders(token) }),
    inventory: (token: string) => api.get<{ report: any }>('admin/reports/inventory', { headers: getAuthHeaders(token) }),
    products: (token: string) => api.get<{ products: Product[] }>('admin/reports/products', { headers: getAuthHeaders(token) }),
    paymentMethods: (token: string) => api.get<{ report: any }>('admin/reports/payment-methods', { headers: getAuthHeaders(token) }),
  },
  overview: {
    report: (token: string) => api.get<{ overview: AdminOverviewReport }>(
      'admin/overview',
      { headers: getAuthHeaders(token), skipCache: true, retries: 0 },
    ),
  },
  loyalty: {
    overview: (token: string) => api.get<{ overview: any; settings: LoyaltySettings }>('loyalty/overview', { headers: getAuthHeaders(token) }),
    customers: (token: string, params: { page: number; per_page: number; search: string }) =>
      api.get<{ customers: LoyaltyAccount[]; total: number; pages: number; page: number; per_page: number }>(
        `loyalty/customers?page=${params.page}&per_page=${params.per_page}&search=${encodeURIComponent(params.search)}`,
        { headers: getAuthHeaders(token) }
      ),
    customerDetail: (token: string, accountId: number) =>
      api.get<{ account: LoyaltyAccount; transactions: LoyaltyTransaction[]; orders: any[]; redemptions: any[] }>(`loyalty/customers/${accountId}`, { headers: getAuthHeaders(token) }),
    adjust: (token: string, accountId: number, points: number, reason: string, type = 'adjustment') =>
      api.post<{ account: LoyaltyAccount; transaction: LoyaltyTransaction }>('admin/loyalty/adjust', { account_id: accountId, points, reason, type }, { headers: getAuthHeaders(token) }),
    settings: {
      get: (token: string) => api.get<{ settings: LoyaltySettings }>('admin/loyalty/settings', { headers: getAuthHeaders(token) }),
      update: (token: string, settings: Partial<LoyaltySettings>) =>
        api.put<{ settings: LoyaltySettings }>('admin/loyalty/settings', settings, { headers: getAuthHeaders(token) }),
    },
  },
  mpesa: {
    config: {
      get: (token: string) => api.get<{ config: MpesaConfig }>('admin/mpesa/config', { headers: getAuthHeaders(token) }),
      update: (token: string, config: Partial<MpesaConfig>) => api.post<{ config: MpesaConfig }>('admin/mpesa/config', config, { headers: getAuthHeaders(token) }),
    },
    transactions: (token: string, params: { page: number; per_page: number; status?: string; phone?: string }) => {
      const search = new URLSearchParams()
      search.set('page', String(params.page))
      search.set('per_page', String(params.per_page))
      if (params.status) search.set('status', params.status)
      if (params.phone) search.set('phone', params.phone)
      return api.get<{ transactions: MpesaTransaction[]; page: number; per_page: number; total: number; pages: number }>(`admin/mpesa/transactions?${search.toString()}`, { headers: getAuthHeaders(token) })
    },
    reconcile: (token: string, checkoutRequestId: string) =>
      api.post<{ query_result: any; transaction: MpesaTransaction }>('admin/mpesa/reconcile', { checkout_request_id: checkoutRequestId }, { headers: getAuthHeaders(token) }),
  },
  settings: {
    get: (token: string) => api.get<{ settings: Record<string, string> }>('admin/settings', { headers: getAuthHeaders(token) }),
    update: (token: string, settings: Record<string, string>) => api.put<{ settings: Record<string, string> }>('admin/settings', settings, { headers: getAuthHeaders(token) }),
  },
  uploads: {
    upload: async (token: string, file: File): Promise<string> => {
      const form = new FormData()
      form.append('file', file)
      const response = await fetch(buildUrl('admin/uploads'), {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: form,
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new ApiError(payload.error || 'Unable to upload image.', response.status, payload)
      const imageUrl = String(payload.image_url || payload.url || '').trim()
      if (!imageUrl) throw new ApiError('The upload server did not return an image URL.', response.status, payload)
      return imageUrl
    },
  },
  wallet: {
    listRecharges: (token: string, params: { page: number; per_page: number; status?: string; search?: string }) => {
      const search = new URLSearchParams()
      search.set('page', String(params.page))
      search.set('per_page', String(params.per_page))
      if (params.status) search.set('status', params.status)
      if (params.search) search.set('search', params.search)
      return api.get<{ recharges: RechargeRequest[]; total: number; pages: number; page: number; per_page: number }>(`wallet/admin/recharges?${search.toString()}`, { headers: getAuthHeaders(token) })
    },
    approveRecharge: (token: string, rechargeId: number, admin_note?: string) =>
      api.post<{ recharge: RechargeRequest; wallet: WalletAccount }>(`wallet/admin/recharges/${rechargeId}/approve`, { admin_note }, { headers: getAuthHeaders(token) }),
    rejectRecharge: (token: string, rechargeId: number, admin_note?: string) =>
      api.post<{ recharge: RechargeRequest }>(`wallet/admin/recharges/${rechargeId}/reject`, { admin_note }, { headers: getAuthHeaders(token) }),
    listWallets: (token: string, params: { page: number; per_page: number; search?: string }) => {
      const search = new URLSearchParams()
      search.set('page', String(params.page))
      search.set('per_page', String(params.per_page))
      if (params.search) search.set('search', params.search)
      return api.get<{ wallets: any[]; total: number; pages: number; page: number; per_page: number }>(`wallet/admin/wallets?${search.toString()}`, { headers: getAuthHeaders(token) })
    },
    getWalletDetail: (token: string, walletId: number) =>
      api.get<{ wallet: WalletAccount; customer: any; transactions: WalletTransaction[]; recharges: RechargeRequest[] }>(`wallet/admin/wallets/${walletId}`, { headers: getAuthHeaders(token) }),
    adjustWallet: (token: string, walletId: number, amount: number, reason: string, type = 'adjustment') =>
      api.post<{ wallet: WalletAccount; transaction: WalletTransaction }>(`wallet/admin/wallets/${walletId}/adjust`, { amount, reason, type }, { headers: getAuthHeaders(token) }),
  },
  delivery: {
    circularConfig: (token: string) =>
      api.get<{
        config: { interval_miles: number; price_per_interval: number; max_radius_miles: number }
        shop_coordinates: { latitude: number; longitude: number; address: string }
        zone_boundaries: Array<{ zone: number; inner_radius_miles: number; outer_radius_miles: number; fee: number }>
      }>('admin/delivery/circular-config', { headers: getAuthHeaders(token), skipCache: true }),
    updateCircularConfig: (token: string, data: {
      interval_miles?: number
      price_per_interval?: number
      max_radius_miles?: number
      shop_latitude?: number
      shop_longitude?: number
      shop_address?: string
    }) =>
      api.put<{ message: string }>('admin/delivery/circular-config', data, { headers: getAuthHeaders(token) }),
    testDistance: (token: string, latitude: number, longitude: number) =>
      api.get<{
        success: boolean
        distance_km: number
        distance_miles: number
        zone_number: number
        delivery_fee: number
        currency: string
        within_max_radius: boolean
        max_radius_miles: number
        shop_coordinates: { latitude: number; longitude: number; address: string }
      }>(`admin/delivery/test-distance?latitude=${latitude}&longitude=${longitude}`, { headers: getAuthHeaders(token), skipCache: true }),
  },
}

export { buildUrl as apiUrl, clearApiCache }
export type { RequestOptions }