import type { Product, Category, Offer, HeroContent, HomepageCategory, Deal, Promotion, CartItem, LoyaltyAccount, LoyaltyRedemption, LoyaltySettings, LoyaltyTransaction, LoyaltyTerms, MpesaTransaction, MpesaConfig, Order, WalletAccount, WalletTransaction, RechargeRequest } from '../storefront/shared'
import { normalizeKenyanPhone } from './phone'

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL
  || (import.meta.env.DEV ? '/api' : '')
).replace(/\/+$/, '')

const resourceCache = new Map<string, { expiresAt: number; request: Promise<unknown> }>()
const RESOURCE_CACHE_MS = 30_000

function buildUrl(path: string): string {
  const base = API_BASE_URL
  const p = path.replace(/^\//, '')
  return base ? `${base}/${p}` : `/${p}`
}

function clearApiCache() {
  resourceCache.clear()
}

interface RequestOptions extends RequestInit {
  timeout?: number
  retries?: number
}

class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public payload?: unknown
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { timeout = 10000, retries = 1, headers, ...fetchOptions } = options
  const url = buildUrl(path)

  // Check cache for GET requests
  const isGet = !fetchOptions.method || fetchOptions.method === 'GET'
  if (isGet) {
    const cached = resourceCache.get(url)
    if (cached && cached.expiresAt > Date.now()) return cached.request as Promise<T>
  }

  const doRequest = (async () => {
    let lastError: Error | null = null

    for (let attempt = 0; attempt <= retries; attempt++) {
      let shouldRetry = true
      try {
        const controller = new AbortController()
        const timeoutId = setTimeout(() => controller.abort(), timeout)

        const response = await fetch(url, {
          ...fetchOptions,
          headers: {
            'Content-Type': 'application/json',
            ...headers,
          },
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

        const contentType = response.headers.get('content-type') || ''
        if (contentType && !contentType.includes('application/json')) {
          shouldRetry = false
          throw new ApiError(`Non-JSON response for ${path}`, response.status)
        }

        return await response.json() as T
      } catch (error) {
        lastError = error instanceof Error ? error : new Error('Unknown error')
        if (shouldRetry && attempt < retries) {
          await new Promise(resolve => setTimeout(resolve, 500 * (attempt + 1)))
        } else {
          break
        }
      }
    }

    throw lastError
  })()

  // Cache GET requests
  if (isGet) {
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
  post: <T>(path: string, body: unknown, options?: RequestOptions) => request<T>(path, { ...options, method: 'POST', body: JSON.stringify(body) }),
  put: <T>(path: string, body: unknown, options?: RequestOptions) => request<T>(path, { ...options, method: 'PUT', body: JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown, options?: RequestOptions) => request<T>(path, { ...options, method: 'PATCH', body: JSON.stringify(body) }),
  delete: <T>(path: string, options?: RequestOptions) => request<T>(path, { ...options, method: 'DELETE' }),
}

export const publicApi = {
  products: {
    list: () => api.get<{ products: Product[] }>('products', { retries: 2 }),
    get: (id: number) => api.get<{ product: Product }>(`products/${id}`, { retries: 2 }),
  },
  categories: {
    list: () => api.get<{ categories: Category[] }>('categories', { retries: 2 }),
    homepage: () => api.get<{ categories: HomepageCategory[] }>('categories/homepage', { retries: 2 }),
  },
  offers: {
    list: () => api.get<{ offers: Offer[] }>('offers', { retries: 2 }),
  },
  deals: {
    list: () => api.get<{ deals: Deal[] }>('deals', { retries: 2 }),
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
  orders: {
    create: (data: { idempotency_key: string; items: Array<{ product_id: number; quantity: number }>; delivery_area: string; customer: { name: string; phone: string; address: string; location: string; instructions: string }; loyalty_points?: number }, loyaltyToken?: string) =>
      api.post<{ order: Order }>('orders', data, loyaltyToken ? { headers: getAuthHeaders(loyaltyToken) } : undefined),
    createPosSale: (data: { items: Array<{ product_id: number; quantity: number }>; payment_method?: string; discount?: number }, token: string) =>
      api.post<{ sale: { receipt_number: string; subtotal: number; discount: number; total: number; payment_method: string; created_at: string; items: Array<{ product_name: string; quantity: number; unit_price: number; total_price: number }> } }>(
        'pos/sales', data, { headers: getAuthHeaders(token) },
      ),
    track: (trackingNumber: string) => api.get<{ order: Order }>(`orders/tracking/${encodeURIComponent(trackingNumber)}`),
  },
  mpesa: {
    stkPush: (data: { phone: string; amount: number; order_id?: number; loyalty_redemption_id?: number }) =>
      api.post<{ checkout_request_id: string; merchant_request_id: string; transaction: MpesaTransaction }>('mpesa/stk-push', data),
    getTransaction: (checkoutRequestId: string) => api.get<{ transaction: MpesaTransaction }>(`mpesa/transaction/${checkoutRequestId}`, { retries: 2 }),
    queryStatus: (checkoutRequestId: string) => api.post<{ transaction: MpesaTransaction; result_code: number; result_desc: string }>('mpesa/query-status', { checkout_request_id: checkoutRequestId }),
  },
  settings: {
    get: () => api.get<{ settings: Record<string, string> }>('settings'),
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
  register: (fullName: string, phone: string, pin: string, confirmPin: string) => {
    const normalizedPhone = normalizeKenyanPhone(phone)
    if (!normalizedPhone) throw new Error('Enter a valid Kenyan mobile number.')
    return api.post<{ token: string; customer: any; loyalty: LoyaltyAccount | null }>('customer/register', {
      full_name: fullName,
      phone: normalizedPhone,
      pin,
      confirm_pin: confirmPin,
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
  products: {
    list: (token: string) => api.get<{ products: Product[] }>('admin/products', { headers: getAuthHeaders(token) }),
    create: (token: string, data: Partial<Product>) => api.post<{ product: Product }>('admin/products', data, { headers: getAuthHeaders(token) }),
    update: (token: string, id: number, data: Partial<Product>) => api.put<{ product: Product }>(`admin/products/${id}`, data, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; id: number }>(`admin/products/${id}`, { headers: getAuthHeaders(token) }),
  },
  categories: {
    list: (token: string) => api.get<{ categories: Category[] }>('admin/categories', { headers: getAuthHeaders(token) }),
    create: (token: string, data: { name: string; image_url?: string; display_order?: number; is_active?: boolean; show_on_homepage?: boolean }) =>
      api.post<{ category: Category }>('admin/categories', data, { headers: getAuthHeaders(token) }),
    update: (token: string, id: number, data: Partial<{ name: string; image_url: string; display_order: number; is_active: boolean; show_on_homepage: boolean }>) =>
      api.put<{ category: Category }>(`admin/categories/${id}`, data, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; id: number }>(`admin/categories/${id}`, { headers: getAuthHeaders(token) }),
  },
  offers: {
    list: (token: string) => api.get<{ offers: Offer[] }>('admin/offers', { headers: getAuthHeaders(token) }),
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
    list: (token: string) => api.get<{ slides: HeroContent[] }>('admin/content/hero', { headers: getAuthHeaders(token) }),
    create: (token: string, data: Partial<HeroContent>) => api.post<{ slide: HeroContent }>('admin/content/hero', data, { headers: getAuthHeaders(token) }),
    update: (token: string, id: number, data: Partial<HeroContent>) => api.put<{ slide: HeroContent }>('admin/content/hero', { ...data, id }, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; id: number }>('admin/content/hero', { headers: getAuthHeaders(token), body: JSON.stringify({ id }) }),
  },
  deals: {
    list: (token: string) => api.get<{ deals: Deal[] }>('deals', { retries: 2 }),
    adminList: (token: string) => api.get<{ deals: Deal[] }>('admin/deals', { headers: getAuthHeaders(token) }),
    create: (token: string, data: Partial<Deal>) => api.post<{ deal: Deal }>('admin/deals', data, { headers: getAuthHeaders(token) }),
    update: (token: string, id: number, data: Partial<Deal>) => api.put<{ deal: Deal }>(`admin/deals/${id}`, data, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; id: number }>(`admin/deals/${id}`, { headers: getAuthHeaders(token) }),
  },
  orders: {
    list: (token: string) => api.get<{ orders: Order[] }>('orders', { headers: getAuthHeaders(token) }),
    adminList: (token: string) => api.get<{ orders: Order[] }>('admin/orders', { headers: getAuthHeaders(token) }),
    updateStatus: (token: string, id: number, status: string, whatsappStatus?: string, note?: string) =>
      api.put<{ order: Order }>(`admin/orders/${id}/status`, { status, whatsapp_status: whatsappStatus, note }, { headers: getAuthHeaders(token) }),
    delete: (token: string, id: number) => api.delete<{ deleted: boolean; order: Order }>(`admin/orders/${id}`, { headers: getAuthHeaders(token) }),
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
      return String(payload.image_url || payload.url || '')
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
}

export { ApiError, buildUrl as apiUrl, clearApiCache }
export type { RequestOptions }