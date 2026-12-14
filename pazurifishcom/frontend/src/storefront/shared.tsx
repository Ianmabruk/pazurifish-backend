import type { ImgHTMLAttributes } from 'react'
import { publicApi, authApi, customerApi, walletApi, loyaltyApi, adminApi, apiUrl, clearApiCache, type ApiError } from '../lib/api'

export const APPROVED_PRODUCT_CATEGORIES = [
  'Raw Fish Butchery',
  'Cooked Fish & Kraft Kitchen',
  'Combos & Snacks',
  'Others',
] as const

export type Category = 'All Products' | typeof APPROVED_PRODUCT_CATEGORIES[number]

export type HomepageCategory = {
  id: number
  name: string
  description?: string
  slug?: string
  image_url: string
  display_order: number
  is_active: boolean
  show_on_homepage: boolean
}

export type Product = {
  id: number
  sku?: string
  name: string
  category: string
  category_id?: number | null
  description: string
  price?: number
  selling_price?: number
  unit: string
  image?: string
  image_url?: string
  stock_quantity?: number
  minimum_stock?: number
  is_available?: boolean
  specifications?: string
  demo_only?: boolean
  featured?: boolean
  status?: 'Active' | 'Draft' | 'Out of Stock'
  discount_price?: number | null
  serving_sizes?: string[]
  variations?: ProductVariation[]
}

export const KITCHEN_SERVING_SIZE_OPTIONS = [
  '1 Person',
  '2–3 People',
  '4–5 People',
  '6–7 People',
] as const

export type ProductVariation = {
  id: number
  product_id: number
  name: string
  size_label: string
  selling_price: number
  price: number
  stock_quantity: number
  is_active: boolean
  display_order: number
}

export type CartItem = Product & {
  quantity: number
  variation_id?: number
  variation_name?: string
}

export const CART_STORAGE_KEY = 'pazuri-cart-v1'

export const normalizeCartItems = (value: unknown): CartItem[] => {
  if (!Array.isArray(value)) return []

  const normalized = new Map<string, CartItem>()
  value.forEach((entry) => {
    if (!entry || typeof entry !== 'object') return
    const item = entry as CartItem
    if (!Number.isInteger(item.id) || item.id <= 0) return
    const quantity = Math.max(1, Math.floor(Number(item.quantity) || 1))
    const cartKey = `${item.id}:${item.variation_id || 0}`
    const existing = normalized.get(cartKey)
    if (existing) {
      existing.quantity += quantity
    } else {
      normalized.set(cartKey, { ...item, quantity })
    }
  })
  return Array.from(normalized.values())
}

export const readCartItems = (): CartItem[] => {
  if (typeof window === 'undefined') return []
  try {
    return normalizeCartItems(JSON.parse(localStorage.getItem(CART_STORAGE_KEY) || '[]'))
  } catch {
    return []
  }
}

export const writeCartItems = (items: CartItem[]) => {
  const normalized = normalizeCartItems(items)
  if (typeof window !== 'undefined') {
    localStorage.setItem(CART_STORAGE_KEY, JSON.stringify(normalized))
    window.dispatchEvent(new CustomEvent('pazuri:cartchange', {
      detail: normalized.reduce((total, item) => total + item.quantity, 0),
    }))
  }
  return normalized
}

export const getProductPricing = (product: Pick<Product, 'price' | 'selling_price' | 'discount_price'>) => {
  const listedPrice = Number(product.price ?? product.selling_price ?? 0)
  const discountPrice = Number(product.discount_price)
  if (Number.isFinite(discountPrice) && discountPrice > 0 && discountPrice < listedPrice) {
    return { price: discountPrice, originalPrice: listedPrice }
  }
  if (Number.isFinite(discountPrice) && discountPrice > listedPrice) {
    return { price: listedPrice, originalPrice: discountPrice }
  }
  return { price: listedPrice, originalPrice: undefined }
}

export type Offer = {
  id: number
  product_id?: number
  product_name?: string
  title: string
  description: string
  image_url?: string
  badge?: string
  promo_price?: number
  original_price?: number
  discount_type?: string
  discount_value?: number
  is_published?: boolean
  ends_at?: string
  start_date?: string
  expiry_date?: string
  cta_label?: string
  cta_url?: string
  display_location?: 'offers' | 'deals'
  product?: Product
  demo_only?: boolean
}

export type Deal = {
  id: number
  title: string
  description: string
  image_url?: string
  deal_type: string
  product_ids: number[]
  original_price: number
  deal_price: number
  discount_amount: number
  discount_percentage: number
  discount_info: string
  start_date?: string | null
  end_date?: string | null
  is_active: boolean
  is_featured: boolean
  display_order: number
  display_location?: 'offers' | 'deals'
  created_at?: string | null
  updated_at?: string | null
}

export type HeroContent = {
  title: string
  subtitle: string
  description?: string
  image_url: string
  cta_label?: string
  cta_url?: string
}

export type Promotion = {
  id: number
  title: string
  description: string
  image_url?: string
  badge?: string
  discount_type: 'percentage' | 'fixed'
  discount_value: number
  product_ids: number[]
  category_ids: number[]
  original_price: number
  promo_price: number
  start_date?: string
  end_date?: string
  is_active: boolean
  is_featured: boolean
  display_order: number
  cta_label: string
  cta_url: string
  is_currently_active: boolean
}

export type LoyaltySettings = {
  points_per_kes: string
  point_value_kes: string
  min_redemption_points: string
  max_redemption_percent: string
  min_order_for_points: string
  points_expire_days: string
  earn_on_discounted: string
  earn_on_redeemed_portion: string
  programme_active: string
}

export type LoyaltyAccount = {
  id: number
  customer_name: string
  phone: string
  email: string
  available_points: number
  total_earned: number
  total_redeemed: number
  is_active: boolean
  last_activity_at?: string
  created_at?: string
}

export type LoyaltyTransaction = {
  id: number
  account_id: number
  transaction_type: string
  points: number
  balance_after: number
  reference_type?: string
  reference_id?: string
  description: string
  order_amount?: number
  admin_id?: number
  created_at: string
}

export type LoyaltyRedemption = {
  id: number
  account_id: number
  order_id?: number
  points_reserved: number
  monetary_value: number
  status: 'pending' | 'confirmed' | 'released' | 'expired'
  expires_at: string
  confirmed_at?: string
  created_at: string
}

export type LoyaltyConsent = {
  id: number
  account_id: number
  terms_version: string
  accepted: boolean
  accepted_at?: string
  created_at?: string
}

export type WalletAccount = {
  id: number
  customer_id: number
  balance: number
  total_deposited: number
  total_spent: number
  is_active: boolean
  created_at?: string
}

export type WalletTransaction = {
  id: number
  account_id: number
  transaction_type: string
  amount: number
  balance_after: number
  reference_type?: string
  reference_id?: string
  description: string
  status: string
  admin_id?: number
  created_at: string
}

export type RechargeRequest = {
  id: number
  customer_id: number
  customer_name?: string
  phone?: string
  amount: number
  payment_reference: string
  payment_method: string
  status: 'pending' | 'approved' | 'rejected'
  admin_note?: string
  approved_by?: number
  approved_at?: string
  created_at: string
}

export type LoyaltyTerms = {
  version: string
  title: string
  intro: string
  sections: Array<{
    title: string
    content: string
  }>
  privacy_policy_url: string
  terms_conditions_url: string
  decline_button: string
  accept_button: string
}

export type MpesaTransaction = {
  id: number
  order_id?: number
  loyalty_redemption_id?: number
  phone: string
  customer_name?: string
  amount: number
  account_reference: string
  transaction_desc: string
  checkout_request_id: string
  merchant_request_id: string
  mpesa_receipt_number?: string
  transaction_date?: string
  result_code?: number
  result_desc?: string
  callback_data?: string
  status: 'initiated' | 'pending' | 'completed' | 'failed' | 'cancelled' | 'timeout'
  retry_count: number
  last_retry_at?: string
  created_at: string
  updated_at: string
  completed_at?: string
}

export type MpesaConfig = {
  env: string
  consumer_key: string
  consumer_secret: string
  shortcode: string
  passkey: string
  callback_url: string
  transaction_type: string
  account_reference: string
  is_active: boolean
}

export type Order = {
  id: number
  order_number: string
  tracking_number: string
  idempotency_key: string | null
  customer_name: string
  customer_phone: string
  delivery_area: string
  delivery_address: string
  source: string
  subtotal: number
  discount: number
  delivery_fee: number
  total: number
  amount_paid?: number
  amount_due?: number
  order_status: string
  payment_status: string
  payment_history?: Array<{
    id: number
    payment_method: string
    payment_reference: string | null
    amount: number
    verification_source: string
    note: string
    verified_at: string | null
    verified_by?: number | null
  }>
  whatsapp_status: string
  items: Array<{
    id: number
    product_id: number
    product_name: string
    quantity: number
    unit_price: number
    total_price: number
  }>
  created_at: string
  status_history: Array<{
    id: number
    status: string
    note: string
    updated_by?: string
    admin_id?: number | null
    created_at: string
  }>
  delivery_zone: string | null
  destination_name: string | null
  destination_type: string | null
  destination_address: string | null
  additional_location_details: string
  building_location_details?: string
  dispatch_hub: string | null
}

export type DeliveryZone = {
  id: number
  code?: string | null
  name: string
  fee_kes: number
  minimum_order_amount?: number
  dispatch_hub: string
  is_active: boolean
  created_at: string | null
  updated_at: string | null
}

export type DeliveryDestination = {
  id: number
  zone_id: number
  fee_kes: number
  name: string
  type: string
  corridor?: string
  address: string
  latitude: number | null
  longitude: number | null
  is_active: boolean
  created_at: string | null
  updated_at: string | null
}

export type DeliveryZoneCalculateRequest = {
  latitude: number
  longitude: number
}

export type DeliveryZoneCalculateResponse = {
  success: boolean
  distance_km: number
  distance_miles: number
  zone_number: number
  delivery_fee: number
  currency: string
  shop_coordinates: { latitude: number; longitude: number; address: string }
  error?: string
  max_radius_miles?: number
}

export type DeliveryCircularZoneBoundary = {
  zone: number
  inner_radius_miles: number
  outer_radius_miles: number
  fee: number
}

export type DeliveryCircularZonesResponse = {
  shop_coordinates: { latitude: number; longitude: number; address: string }
  zone_boundaries: DeliveryCircularZoneBoundary[]
  config: { interval_miles: number; price_per_interval: number; max_radius_miles: number }
}

export type DeliveryShopCoordinatesResponse = {
  latitude: number
  longitude: number
  address: string
}

export type BusinessHoursStatus = {
  timezone: 'Africa/Nairobi'
  schedule: Record<string, { open: string; close: string }>
  manual_status: 'AUTO' | 'OPEN' | 'CLOSED'
  ordering_enabled: boolean
  is_open: boolean
  can_order: boolean
  next_open_at: string | null
  message: string
}

// Category name mapping from legacy names to approved categories
export const CATEGORY_NAME_MAP: Record<string, string> = {
  'fish butchery': 'Raw Fish Butchery',
  'fish butcheries': 'Raw Fish Butchery',
  'raw fish': 'Raw Fish Butchery',
  'raw fish butchery': 'Raw Fish Butchery',
  'fish and craft': 'Cooked Fish & Kraft Kitchen',
  'fish & craft': 'Cooked Fish & Kraft Kitchen',
  'fish and craft kitchen': 'Cooked Fish & Kraft Kitchen',
  'fish & craft kitchen': 'Cooked Fish & Kraft Kitchen',
  'fish and kraft kitchen': 'Cooked Fish & Kraft Kitchen',
  'fish & kraft kitchen': 'Cooked Fish & Kraft Kitchen',
  'cooked fish and kraft kitchen': 'Cooked Fish & Kraft Kitchen',
  'cooked fish & kraft kitchen': 'Cooked Fish & Kraft Kitchen',
  'fish and kitchen': 'Cooked Fish & Kraft Kitchen',
  'kitchen': 'Cooked Fish & Kraft Kitchen',
  'combos': 'Combos & Snacks',
  'combos and snacks': 'Combos & Snacks',
  'combos & snacks': 'Combos & Snacks',
  'others': 'Others',
  'other': 'Others',
  'miscellaneous': 'Others',
  'accessories': 'Others',
  'merchandise': 'Others',
  'drinks': 'Others',
}

export const normalizeCategoryName = (name: string): string => {
  const lower = name.toLowerCase().trim()
  return CATEGORY_NAME_MAP[lower] || name
}

export const DEFAULT_SHOP_CATEGORIES: HomepageCategory[] = [
  { id: -1, name: 'Raw Fish Butchery', image_url: '/images/products/fish-cuts.jpg', display_order: 0, is_active: true, show_on_homepage: true },
  { id: -2, name: 'Cooked Fish & Kraft Kitchen', image_url: '/images/products/fish-and-chips.jpg', display_order: 1, is_active: true, show_on_homepage: true },
  { id: -3, name: 'Combos & Snacks', image_url: '/images/products/family-combo.jpg', display_order: 2, is_active: true, show_on_homepage: true },
  { id: -4, name: 'Others', image_url: '/images/products/fresh-drink.jpg', display_order: 3, is_active: true, show_on_homepage: true },
]

export const categorySlugFor = (name: string) =>
  normalizeCategoryName(name).toLowerCase().trim().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')

export const getShopCategories = (categories: HomepageCategory[], includeHidden = false) => {
  const allowedNames = new Set(DEFAULT_SHOP_CATEGORIES.map((category) => category.name))
  const normalizedCategories = new Map<string, { category: HomepageCategory; isCanonicalName: boolean }>()

  categories.forEach((category) => {
    const name = normalizeCategoryName(category.name)
    if (
      !allowedNames.has(name)
      || category.is_active === false
      || (!includeHidden && category.show_on_homepage === false)
    ) return

    const current = normalizedCategories.get(name)
    const isCanonicalName = category.name.trim() === name
    if (!current || (isCanonicalName && !current.isCanonicalName)) {
      normalizedCategories.set(name, {
        category: { ...category, name },
        isCanonicalName,
      })
    }
  })

  return Array.from(normalizedCategories.values(), ({ category }) => {
    const fallback = DEFAULT_SHOP_CATEGORIES.find((item) => item.name === category.name)
    return { ...fallback, ...category, image_url: category.image_url || fallback?.image_url || '' }
  })
}

export const formatInteger = (value: number | string) =>
  new Intl.NumberFormat('en-KE', { maximumFractionDigits: 0 }).format(Number(value) || 0)

export const formatKsh = (value: number | string, fractionDigits = 0) =>
  `KSh ${new Intl.NumberFormat('en-KE', {
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(Number(value) || 0)}`

export const formatPercentage = (value: number | string) =>
  `${formatInteger(value)}%`

const knownLocalImages: Record<string, string> = {
  'photo-1544943910-4c1dc44aab77': '/images/products/fish-cuts.jpg',
  'photo-1519708227418-c8fd9a32b7a2': '/images/products/fresh-fish.jpg',
  'photo-1546173159-315724a31696': '/images/products/fresh-drink.jpg',
  'photo-1510130387422-82bed34b37e9': '/images/products/nile-perch.jpg',
  'photo-1559847844-5315695dadae': '/images/products/fish-and-chips.jpg',
  'photo-1579208030886-b937da0925dc': '/images/products/fish-and-chips.jpg',
  'photo-1515516969-d4008cc6241a': '/images/products/family-combo.jpg',
  'photo-1535399831218-d5bd36d1a6b3': '/images/products/nile-perch.jpg',
}

const imageDimensions: Record<string, { width: number; height: number }> = {
  '/images/hero-seafood.png': { width: 1000, height: 667 },
  '/images/products/family-combo.jpg': { width: 1000, height: 1500 },
  '/images/products/fish-and-chips.jpg': { width: 1000, height: 667 },
  '/images/products/fish-cuts.jpg': { width: 1000, height: 1333 },
  '/images/products/fresh-drink.jpg': { width: 1000, height: 1500 },
  '/images/products/fresh-fish.jpg': { width: 1000, height: 667 },
  '/images/products/kitchen-meal.jpg': { width: 1000, height: 676 },
  '/images/products/nile-perch.jpg': { width: 1000, height: 667 },
}

export const FALLBACK_PRODUCT_IMAGE = '/images/products/fresh-fish.jpg'

export const localImage = (source?: string, fallback = FALLBACK_PRODUCT_IMAGE) => {
  if (!source) return fallback
  const photoId = source.match(/photo-[\w-]+/)?.[0]
  return photoId && knownLocalImages[photoId] ? knownLocalImages[photoId] : source
}

type StorefrontImageProps = Omit<ImgHTMLAttributes<HTMLImageElement>, 'src' | 'srcSet' | 'sizes' | 'width' | 'height'> & {
  source?: string
  fallback?: string
  sizes?: string
}

export function StorefrontImage({
  source,
  fallback = FALLBACK_PRODUCT_IMAGE,
  sizes = '(max-width: 760px) 72vw, (max-width: 980px) 30vw, 25vw',
  loading = 'lazy',
  decoding = 'async',
  onError,
  ...imageProps
}: StorefrontImageProps) {
  const image = localImage(source, fallback)
  const fallbackImage = localImage(fallback, fallback)
  const dimensions = imageDimensions[image]
  const optimizedImage = dimensions
    ? image.replace(/\.(?:jpg|png)$/i, '-1000.webp')
    : image
  const srcSet = dimensions
    ? `${image.replace(/\.(?:jpg|png)$/i, '-640.webp')} 640w, ${optimizedImage} 1000w`
    : undefined

  return (
    <img
      {...imageProps}
      src={optimizedImage}
      srcSet={srcSet}
      sizes={srcSet ? sizes : undefined}
      width={dimensions?.width}
      height={dimensions?.height}
      loading={loading}
      decoding={decoding}
      onError={(event) => {
        onError?.(event)
        const target = event.currentTarget
        if (target.dataset.fallbackApplied) return
        target.dataset.fallbackApplied = 'true'
        target.removeAttribute('srcset')
        target.removeAttribute('sizes')
        target.src = fallbackImage
      }}
    />
  )
}

// Re-export API client
export { publicApi, authApi, customerApi, walletApi, loyaltyApi, adminApi, apiUrl, clearApiCache, type ApiError }