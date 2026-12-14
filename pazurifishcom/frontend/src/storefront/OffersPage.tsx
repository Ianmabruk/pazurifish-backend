import { useEffect, useState } from 'react'
import { ArrowLeft, ShoppingBag, Tag } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import PazuriBrand from '../components/PazuriBrand/PazuriBrand.jsx'
import { Button, EmptyState, LoadingState, ProductCard } from '../components/SharedComponents'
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

const offerGridClasses = 'grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4';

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

  return (
    <div className="category-shop-page offers-dashboard">
      <header className="detail-topbar">
        <button className="detail-back-mobile" onClick={() => navigate('/')} aria-label="Back to store homepage">
          <ArrowLeft size={20} strokeWidth={2} />
        </button>
        <div className="brand-block"><PazuriBrand iconSize={52} /></div>
        <div className="offers-topbar-actions">
          <Button variant="secondary" onClick={() => navigate('/shop')}>
            <ShoppingBag size={16} aria-hidden="true" />
            Shop
          </Button>
          <Button variant="primary" onClick={() => navigate('/#checkout')} aria-label={`Go to checkout, ${cartCount} cart items`}>
            <ShoppingBag size={16} aria-hidden="true" />
            Cart{cartCount > 0 ? ` (${cartCount})` : ''}
          </Button>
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
          <div className={offerGridClasses}>
            {offers.map(({ offer, product }) => {
              const productPricing = product ? getProductPricing(product) : undefined
              const originalPrice = Number(offer.original_price) > 0
                ? Number(offer.original_price)
                : productPricing?.originalPrice ?? productPricing?.price ?? 0
              const offerPrice = Number(offer.promo_price)
              const price = offerPrice > 0
                ? offerPrice
                : productPricing?.price ?? 0
              const hasDiscount = originalPrice > price && price > 0
              const discount = hasDiscount ? Math.round((1 - price / originalPrice) * 100) : undefined
              const title = product?.name || offer.product_name || offer.title
              const image = localImage(offer.image_url || product?.image_url || product?.image)

              if (!product) {
                return (
                  <article className="product-card-new card card-interactive" key={offer.id}>
                    <div className="product-card-image-wrap-new">
                      <img src={image} alt="" className="product-card-image-new" loading="lazy" />
                      <div className="product-card-badge-new"><span className="promo-badge-swing">{offer.badge || 'SPECIAL'}</span></div>
                    </div>
                    <div className="product-card-info-new">
                      <h3 className="product-card-name-new">{title}</h3>
                      {offer.description && <p className="product-card-description-new">{offer.description}</p>}
                      {price > 0 && (
                        <div className="product-card-price-row-new">
                          <strong className="product-card-price-new">{new Intl.NumberFormat('en-KE', { style: 'currency', currency: 'KES', maximumFractionDigits: 0 }).format(price)}</strong>
                          {originalPrice > price && <del className="product-card-original-price-new">{new Intl.NumberFormat('en-KE', { style: 'currency', currency: 'KES', maximumFractionDigits: 0 }).format(originalPrice)}</del>}
                        </div>
                      )}
                      {hasDiscount && (
                        <p className="product-card-discount-new">{discount}% OFF</p>
                      )}
                      <Button
                        variant="primary"
                        size="sm"
                        fullWidth
                        onClick={() => addToCart(product, price, originalPrice)}
                        style={{ background: '#FF9500', color: 'white' }}
                        aria-disabled={product.is_available === false || Number(product.stock_quantity ?? 0) <= 0}
                      >
                        {product.is_available === false || Number(product.stock_quantity ?? 0) <= 0 ? 'Out of Stock' : 'Add to Cart'}
                      </Button>
                    </div>
                  </article>
                )
              }

              return (
                <ProductCard
                  key={offer.id}
                  image={image}
                  name={title}
                  description={offer.description || product?.description}
                  price={price}
                  originalPrice={hasDiscount ? originalPrice : undefined}
                  discount={discount}
                  badge={offer.badge || 'SPECIAL'}
                  onAddToCart={() => addToCart(product, price, originalPrice)}
                  onViewDetails={() => navigate(`/products/${product.id}`)}
                  outOfStock={product.is_available === false || Number(product.stock_quantity ?? 0) <= 0}
                />
              )
            })}
          </div>
        )}
      </main>
    </div>
  )
}