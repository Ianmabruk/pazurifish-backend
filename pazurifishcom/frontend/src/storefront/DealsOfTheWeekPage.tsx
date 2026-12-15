import { useEffect, useState } from 'react'
import { ArrowLeft, Home, ShoppingBag, Star, Tag, ShoppingCart } from 'lucide-react'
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
  type Deal,
  type Product,
} from './shared'

type DealCardData = {
  deal: Deal
  product?: Product
}

const isDealActive = (deal: Deal, now: number) => {
  if (deal.is_active === false) return false
  const startsAt = deal.start_date ? Date.parse(deal.start_date) : Number.NaN
  const endsAt = deal.end_date ? Date.parse(deal.end_date) : Number.NaN
  if (Number.isFinite(startsAt) && startsAt > now) return false
  if (Number.isFinite(endsAt) && endsAt < now) return false
  return true
}

export default function DealsOfTheWeekPage() {
  const navigate = useNavigate()
  const [deals, setDeals] = useState<DealCardData[]>([])
  const [cart, setCart] = useState<CartItem[]>(() => readCartItems())
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retryCount, setRetryCount] = useState(0)
  const [feedback, setFeedback] = useState('')

  useEffect(() => {
    let active = true
    const loadDeals = async () => {
      setLoading(true)
      setError('')
      clearApiCache()
      try {
        const { deals: responseDeals } = await publicApi.deals.list()
        const currentDeals = (Array.isArray(responseDeals) ? responseDeals : [])
          .filter((deal) => isDealActive(deal, Date.now()))
          .sort((a, b) => (a.display_order || 0) - (b.display_order || 0))

        if (!currentDeals.length) {
          if (active) setDeals([])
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
        setDeals(currentDeals.map((deal) => ({
          deal,
          product: deal.product_ids?.[0] ? productById.get(deal.product_ids[0]) : undefined,
        })))
      } catch (loadError) {
        if (!active) return
        console.error('Unable to load active deals.', loadError)
        setError(loadError instanceof Error ? loadError.message : 'Unable to load deals right now.')
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadDeals()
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
  const dealProducts = deals.flatMap(({ deal, product }) => {
    if (!product) return []
    const originalPrice = Number(deal.original_price) > 0
      ? Number(deal.original_price)
      : getProductPricing(product).originalPrice ?? getProductPricing(product).price
    const dealPrice = Number(deal.deal_price) > 0
      ? Number(deal.deal_price)
      : getProductPricing(product).price
    if (!product.id) return []
    return [{
      ...product,
      name: product.name || deal.title,
      description: deal.description || product.description,
      image_url: deal.image_url || product.image_url || product.image,
      image: deal.image_url || product.image_url || product.image,
      selling_price: originalPrice,
      price: originalPrice,
      discount_price: originalPrice > dealPrice ? dealPrice : null,
      is_available: product.is_available !== false && Number(product.stock_quantity ?? 0) > 0,
    }]
  })

  return (
    <div className="category-shop-page deals-of-the-week-page">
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
            <p className="section-kicker"><Star size={15} aria-hidden="true" /> PAZURI FISH DEALS OF THE WEEK</p>
            <h1>Deals of the Week</h1>
            <p>Exclusive weekly deals on fresh seafood. Updated every week.</p>
          </div>
        </div>

        {feedback && <p className="form-success" role="status">{feedback}</p>}
        {loading ? (
          <LoadingState message="Loading current deals…" />
        ) : error ? (
          <EmptyState
            icon={<Star size={32} />}
            title="Deals couldn't be loaded"
            message={error}
            action={{ label: 'Try again', onClick: () => setRetryCount((count) => count + 1) }}
          />
        ) : deals.length === 0 ? (
          <EmptyState
            icon={<Star size={32} />}
            title="No active deals this week"
            message="Check back next week for new exclusive deals on fresh seafood."
            action={{ label: 'Browse the shop', onClick: () => navigate('/shop') }}
          />
        ) : (
          <ProductCatalogSection
            id="deals-of-the-week"
            className="deals-product-catalog"
            categories={['All Deals']}
            products={dealProducts}
            onAddToCart={(product) => {
              const dealData = deals.find(({ product: linked }) => linked?.id === product.id)
              if (!dealData) return
              const originalPrice = Number(dealData.deal.original_price) > 0
                ? Number(dealData.deal.original_price)
                : getProductPricing(product).originalPrice ?? getProductPricing(product).price
              const dealPrice = Number(dealData.deal.deal_price) > 0
                ? Number(dealData.deal.deal_price)
                : getProductPricing(product).price
              addToCart(product, dealPrice, originalPrice)
            }}
            onViewDetails={(product) => navigate(`/products/${product.id}`)}
            showSort={false}
            loading={false}
            headingText={null}
            showDescriptions={true}
            uppercaseTitles={false}
            discountBadge={(product) => {
              const dealData = deals.find(({ product: linked }) => linked?.id === product.id)
              if (!dealData) return undefined
              const originalPrice = Number(dealData.deal.original_price) > 0
                ? Number(dealData.deal.original_price)
                : getProductPricing(product).originalPrice ?? getProductPricing(product).price
              const dealPrice = Number(dealData.deal.deal_price) > 0
                ? Number(dealData.deal.deal_price)
                : getProductPricing(product).price
              if (!(originalPrice > dealPrice && dealPrice > 0)) return undefined
              return `${Math.round((1 - dealPrice / originalPrice) * 100)}% OFF`
            }}
          />
        )}
      </main>
    </div>
  )
}