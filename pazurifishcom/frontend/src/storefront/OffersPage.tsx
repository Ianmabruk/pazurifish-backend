import { useEffect, useState } from 'react'
import { ArrowLeft, Home, ShoppingBag, Tag, ShoppingCart } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import PazuriBrand from '../components/PazuriBrand/PazuriBrand.jsx'
import { Button, EmptyState, LoadingState, ProductCatalogSection } from '../components/SharedComponents'
import {
  CART_STORAGE_KEY,
  clearApiCache,
  getProductPricing,
  localImage,
  publicApi,
  readCartItems,
  writeCartItems,
  type CartItem,
  type Offer,
  type Product,
} from './shared'

type OfferCardData = {
  offer: Offer
  product?: Product
}

const isOfferCurrent = (offer: Offer, now: number) => {
  if (offer.is_published === false) return false
  const startsAt = offer.start_date ? Date.parse(offer.start_date) : Number.NaN
  const endsAt = offer.ends_at || offer.expiry_date
  const expiresAt = endsAt ? Date.parse(endsAt) : Number.NaN
  if (Number.isFinite(startsAt) && startsAt > now) return false
  if (Number.isFinite(expiresAt) && expiresAt < now) return false
  return true
}

export default function OffersPage() {
  const navigate = useNavigate()
  const [offers, setOffers] = useState<OfferCardData[]>([])
  const [cart, setCart] = useState<CartItem[]>(() => readCartItems())
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retryCount, setRetryCount] = useState(0)
  const [feedback, setFeedback] = useState('')

  useEffect(() => {
    let active = true
    const loadOffers = async () => {
      setLoading(true)
      setError('')
      clearApiCache()
      try {
        const { offers: responseOffers } = await publicApi.offers.list()
        const currentOffers = (Array.isArray(responseOffers) ? responseOffers : [])
          .filter((offer) => isOfferCurrent(offer, Date.now()))

        if (!currentOffers.length) {
          if (active) setOffers([])
          return
        }

        const firstPage = await publicApi.products.list({ per_page: 100, page: 1 })
        const products = [...(Array.isArray(firstPage.products) ? firstPage.products : [])]
        const pageCount = Math.max(1, Number(firstPage.pages) || 1)
        if (pageCount > 1) {
          const remainingPages = await Promise.all(
            Array.from({ length: pageCount - 1 }, (_, index) =>
              publicApi.products.list({ per_page: 100, page: index + 2 }),
            ),
          )
          remainingPages.forEach((page) => products.push(...(Array.isArray(page.products) ? page.products : [])))
        }
        if (!active) return

        const productById = new Map(products.map((product) => [product.id, product]))
        setOffers(currentOffers.map((offer) => ({
          offer,
          product: offer.product || productById.get(Number(offer.product_id)),
        })))
      } catch (loadError) {
        if (!active) return
        console.error('Unable to load current offers.', loadError)
        setError(loadError instanceof Error ? loadError.message : 'Unable to load offers right now.')
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadOffers()
    return () => {
      active = false
    }
  }, [retryCount])

  useEffect(() => {
    writeCartItems(cart)
  }, [cart])

  useEffect(() => {
    const syncCart = (event: StorageEvent) => {
      if (event.key === CART_STORAGE_KEY || event.key === null) setCart(readCartItems())
    }
    window.addEventListener('storage', syncCart)
    return () => window.removeEventListener('storage', syncCart)
  }, [])

  const addToCart = (product: Product, price: number, originalPrice: number) => {
    const existing = cart.find((item) => item.id === product.id)
    const stock = Number(product.stock_quantity ?? 0)
    if (product.is_available === false || stock <= 0 || (existing && existing.quantity >= stock)) {
      setFeedback(`${product.name} is currently unavailable.`)
      return
    }
    const cartProduct = {
      ...product,
      price,
      selling_price: price,
      discount_price: originalPrice > price ? originalPrice : null,
    }
    setCart((current) => {
      const currentItem = current.find((item) => item.id === product.id)
      return currentItem
        ? current.map((item) => item.id === product.id ? { ...item, ...cartProduct, quantity: item.quantity + 1 } : item)
        : [...current, { ...cartProduct, quantity: 1, image: localImage(product.image_url || product.image) }]
    })
    setFeedback(`${product.name} added to your cart.`)
  }

  const cartCount = cart.reduce((total, item) => total + item.quantity, 0)
  const offerProducts = offers.flatMap(({ offer, product }) => {
    if (!product) return []
    const originalPrice = Number(offer.original_price) > 0
      ? Number(offer.original_price)
      : getProductPricing(product).originalPrice ?? getProductPricing(product).price
    const offerPrice = Number(offer.promo_price) > 0
      ? Number(offer.promo_price)
      : getProductPricing(product).price
    if (!product.id) return []
    return [{
      ...product,
      name: product.name || offer.product_name || offer.title,
      description: offer.description || product.description,
      image_url: offer.image_url || product.image_url || product.image,
      image: offer.image_url || product.image_url || product.image,
      selling_price: originalPrice,
      price: originalPrice,
      discount_price: originalPrice > offerPrice ? offerPrice : null,
      is_available: product.is_available !== false && Number(product.stock_quantity ?? 0) > 0,
    }]
  })

  return (
    <div className="category-shop-page offers-dashboard offers-neu-page">
      <header className="detail-topbar">
        <button className="detail-back-mobile" onClick={() => navigate('/')} aria-label="Back to store homepage">
          <ArrowLeft size={20} strokeWidth={2} />
        </button>
        <div className="brand-block"><PazuriBrand iconSize={52} /></div>
        <div className="offers-topbar-actions">
          <button
            type="button"
            className="topbar-home-btn"
            onClick={() => navigate('/')}
            aria-label="Go to homepage"
            title="Home"
          >
            <Home size={20} strokeWidth={2} />
          </button>
          <button
            type="button"
            className="topbar-cart-btn"
            onClick={() => navigate('/#checkout')}
            aria-label={`Go to checkout, ${cartCount} cart items`}
          >
            <ShoppingCart size={18} strokeWidth={2} aria-hidden="true" />
            {cartCount > 0 && (
              <span className="cart-badge" aria-label={`${cartCount} items in cart`}>{cartCount > 99 ? '99+' : cartCount}</span>
            )}
          </button>
        </div>
      </header>

      <main>
        <div className="category-shop-heading">
          <div>
            <p className="section-kicker"><Tag size={15} aria-hidden="true" /> PAZURI FISH SPECIALS</p>
            <h1>Offers</h1>
            <p>Explore current offers published by Pazuri Fish.</p>
          </div>
        </div>

        {feedback && <p className="form-success" role="status">{feedback}</p>}
        {loading ? (
          <LoadingState message="Loading current offers…" />
        ) : error ? (
          <EmptyState
            icon={<Tag size={32} />}
            title="Offers couldn't be loaded"
            message={error}
            action={{ label: 'Try again', onClick: () => setRetryCount((count) => count + 1) }}
          />
        ) : offers.length === 0 ? (
          <EmptyState
            icon={<Tag size={32} />}
            title="No current offers"
            message="Check back soon for the latest Pazuri Fish specials."
            action={{ label: 'Browse the shop', onClick: () => navigate('/shop') }}
          />
        ) : (
          <ProductCatalogSection
            id="offers"
            className="offers-product-catalog"
            categories={['All Offers']}
            products={offerProducts}
            onAddToCart={(product) => {
              const offer = offers.find(({ product: linked }) => linked?.id === product.id)?.offer
              if (!offer) return
              const originalPrice = Number(offer.original_price) > 0
                ? Number(offer.original_price)
                : getProductPricing(product).originalPrice ?? getProductPricing(product).price
              const offerPrice = Number(offer.promo_price) > 0
                ? Number(offer.promo_price)
                : getProductPricing(product).price
              addToCart(product, offerPrice, originalPrice)
            }}
            onViewDetails={(product) => navigate(`/products/${product.id}`)}
            showSort={false}
            loading={false}
            headingText={null}
            showDescriptions={true}
            uppercaseTitles={false}
            discountBadge={(product) => {
              const offer = offers.find(({ product: linked }) => linked?.id === product.id)?.offer
              if (!offer) return undefined
              const originalPrice = Number(offer.original_price) > 0
                ? Number(offer.original_price)
                : getProductPricing(product).originalPrice ?? getProductPricing(product).price
              const offerPrice = Number(offer.promo_price) > 0
                ? Number(offer.promo_price)
                : getProductPricing(product).price
              if (!(originalPrice > offerPrice && offerPrice > 0)) return undefined
              return `${Math.round((1 - offerPrice / originalPrice) * 100)}% OFF`
            }}
          />
        )}
      </main>
    </div>
  )
}