import { useEffect, useState } from 'react'
import { Home, Minus, Plus, X, RotateCcw, ShoppingCart } from 'lucide-react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import PazuriBrand from '../components/PazuriBrand/PazuriBrand.jsx'
import {
  DEFAULT_SHOP_CATEGORIES,
  FALLBACK_PRODUCT_IMAGE,
  formatKsh,
  getProductPricing,
  getShopCategories,
  CART_STORAGE_KEY,
  readCartItems,
  writeCartItems,
  categorySlugFor,
  publicApi,
  localImage,
  StorefrontImage,
  type CartItem,
  type HomepageCategory,
  type Product,
  normalizeCategoryName,
} from './shared'
import { Button, Input, Select, Badge, LoadingState, EmptyState, Modal, ConfirmDialog, ProductCatalogSection } from '../components/SharedComponents'

const LEGACY_CATEGORY_SLUGS: Record<string, string> = {
  'fish-butcheries': 'raw-fish-butchery',
  'fish-butchery': 'raw-fish-butchery',
  raw: 'raw-fish-butchery',
  'fish-and-kraft-kitchen': 'cooked-fish-kraft-kitchen',
  'fish-and-craft-kitchen': 'cooked-fish-kraft-kitchen',
  'cooked-fish-and-kraft-kitchen': 'cooked-fish-kraft-kitchen',
  kitchen: 'cooked-fish-kraft-kitchen',
  combos: 'combos-snacks',
  'combos-and-snacks': 'combos-snacks',
}

export default function CategoryShopPage() {
  const { categorySlug } = useParams()
  const [searchParams] = useSearchParams()
  const resolvedCategorySlug = categorySlug ? (LEGACY_CATEGORY_SLUGS[categorySlug] || categorySlug) : undefined
  const navigate = useNavigate()
  const [products, setProducts] = useState<Product[]>([])
  const [categories, setCategories] = useState<HomepageCategory[]>(DEFAULT_SHOP_CATEGORIES)
  const [categoryId, setCategoryId] = useState<number | null>(null)
  const [categoryName, setCategoryName] = useState(() =>
    DEFAULT_SHOP_CATEGORIES.find((category) => categorySlugFor(category.name) === resolvedCategorySlug)?.name
      || (resolvedCategorySlug ? resolvedCategorySlug.split('-').map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ') : 'Shop'),
  )
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retryCount, setRetryCount] = useState(0)
  const [cart, setCart] = useState<CartItem[]>(() => {
    return readCartItems()
  })
  const [basketOpen, setBasketOpen] = useState(false)
  const [recentlyAddedId, setRecentlyAddedId] = useState<number | null>(null)
  const [searchQuery, setSearchQuery] = useState(() => searchParams.get('search') || '')
  const [showOutOfStock, setShowOutOfStock] = useState(false)
  const [deleteConfirm, setDeleteConfirm] = useState<{ id: number; name: string } | null>(null)
  const [filterOpen, setFilterOpen] = useState(false)
  const [productPage, setProductPage] = useState(1)
  const [hasMoreProducts, setHasMoreProducts] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)

  const handleRetry = () => {
    setRetryCount((c) => c + 1)
    setError('')
  }

  const loadProducts = async (page: number, append = false, isCurrent = () => true) => {
    setLoadingMore(true)
    if (!append) setLoading(true)
    setError('')
    try {
      const categoryPayload = await publicApi.categories.list()
      if (!isCurrent()) return
      const categoryList = Array.isArray(categoryPayload.categories) ? categoryPayload.categories : []
      const shopCategories = getShopCategories(categoryList, true)
      const category = shopCategories.find((item) => categorySlugFor(item.name) === resolvedCategorySlug)
      const resolvedName = category?.name || (resolvedCategorySlug ? resolvedCategorySlug.split('-').map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ') : 'Shop')
      if (resolvedCategorySlug && !category) {
        throw new Error('This product category is not available.')
      }
      const productPayload = await publicApi.products.list({
        per_page: 50,
        page,
        ...(category ? { category_id: category.id } : {}),
      })
      if (!isCurrent()) return
      let serverProducts = Array.isArray(productPayload.products) ? productPayload.products : []

      if (category && serverProducts.length === 0) {
        const legacyPayload = await publicApi.products.list({
          per_page: 50,
          page,
          category: category.name,
        })
        if (!isCurrent()) return
        serverProducts = Array.isArray(legacyPayload.products) ? legacyPayload.products : []
      }

      if (append) {
        setProducts((prev) => [...prev, ...serverProducts])
      } else {
        setProducts(serverProducts)
      }
      setCategories(shopCategories)
      setCategoryId(category?.id ?? null)
      setCategoryName(resolvedName)
      setHasMoreProducts(serverProducts.length >= 50)
      setProductPage(page)
    } catch (loadError) {
      if (!isCurrent()) return
      console.error('Unable to load category products.', loadError)
      setError(loadError instanceof Error ? loadError.message : 'Unable to load this category.')
      if (!append) setProducts([])
    } finally {
      if (isCurrent()) {
        setLoading(false)
        setLoadingMore(false)
      }
    }
  }

  const handleLoadMore = () => {
    loadProducts(productPage + 1, true)
  }

  useEffect(() => {
    let active = true
    const load = async () => {
      await loadProducts(1, false, () => active)
    }

    void load()
    return () => {
      active = false
    }
  }, [resolvedCategorySlug, retryCount])

  useEffect(() => {
    writeCartItems(cart)
  }, [cart])

  useEffect(() => {
    const syncCart = (event: StorageEvent) => {
      if (event.key === CART_STORAGE_KEY) setCart(readCartItems())
    }
    window.addEventListener('storage', syncCart)
    return () => window.removeEventListener('storage', syncCart)
  }, [])

  const addToCart = (product: Product) => {
    const stock = Number(product.stock_quantity ?? 0)
    const currentQuantity = cart.find((item) => item.id === product.id)?.quantity ?? 0
    if (product.is_available === false || stock <= 0 || currentQuantity >= stock) return

    setBasketOpen(true)
    setCart((current) => {
      const existing = current.find((item) => item.id === product.id)
      return existing
        ? current.map((item) => item.id === product.id ? { ...item, quantity: item.quantity + 1 } : item)
        : [...current, { ...product, quantity: 1, price: getProductPricing(product).price, image: localImage(product.image_url || product.image) }]
    })
    setRecentlyAddedId(product.id)
    window.setTimeout(() => setRecentlyAddedId((current) => current === product.id ? null : current), 1400)
  }

  const cartTotal = cart.reduce((total, item) => total + getProductPricing(item).price * item.quantity, 0)
  const cartItemCount = cart.reduce((total, item) => total + item.quantity, 0)

  const updateQuantity = (productId: number, delta: number) => {
    setCart((current) => current.flatMap((item) => {
      if (item.id !== productId) return [item]
      const quantity = item.quantity + delta
      if (quantity <= 0) return []
      if (Number(item.stock_quantity ?? 0) > 0 && quantity > Number(item.stock_quantity)) return [item]
      return [{ ...item, quantity }]
    }))
  }

  const removeFromCart = (productId: number) => setCart((current) => current.filter((item) => item.id !== productId))

  const normalizedCategoryName = normalizeCategoryName(categoryName)

  // Get all unique categories from products for the filter tabs
  const allCategories = ['All Products', ...Array.from(new Set(products.map(p => normalizeCategoryName(p.category))))]

  // Apply filters
  const filteredProducts = products.filter((product) => {
    if (!resolvedCategorySlug) return true
    const belongsToCategory = (
      (categoryId !== null && product.category_id === categoryId)
      || normalizeCategoryName(product.category).toLowerCase() === normalizedCategoryName.toLowerCase()
    )
    if (!belongsToCategory) return false
    return true
  }).filter((product) => {
    if (searchQuery) {
      const query = searchQuery.toLowerCase()
      return product.name.toLowerCase().includes(query) || product.description.toLowerCase().includes(query)
    }
    return true
  }).filter((product) => {
    if (!showOutOfStock && (product.is_available === false || Number(product.stock_quantity ?? 0) <= 0)) return false
    return true
  })

  const openCart = () => {
    if (window.location.pathname === '/') {
      window.dispatchEvent(new Event('pazuri:open-cart'))
    } else {
      navigate('/', { state: { openCart: true } })
    }
  }

  return (
    <div className="category-shop-page">
      <header className="detail-topbar">
        <button type="button" className="category-home-button" onClick={() => navigate('/')} aria-label="Pazuri Fish home">
          <Home size={21} aria-hidden="true" />
        </button>
        <button
          type="button"
          className="basket-button"
          onClick={openCart}
          aria-label={`Open shopping basket with ${cartItemCount} items`}
        >
          <ShoppingCart className="cart-icon" size={22} strokeWidth={2} aria-hidden="true" />
          {cartItemCount > 0 && <span className="cart-count">{cartItemCount}</span>}
        </button>
      </header>

      <main className="category-shop-main">
        {/* Category Navigation Tabs - Desktop */}
        <nav className="shop-category-nav desktop-only" aria-label="Product categories">
          {categories.map((category) => (
            <button
              key={category.name}
              type="button"
              className={category.name === categoryName ? 'active' : ''}
              onClick={() => navigate(`/shop/${categorySlugFor(category.name)}`)}
            >
              {category.name}
            </button>
          ))}
        </nav>
        <div className="category-shop-heading">
          <div>
            <h1>{categoryName}</h1>
          </div>
        </div>

        {loading ? (
          <LoadingState message="Loading products…" />
        ) : error ? (
          <EmptyState
            title="Unable to load products"
            message={error}
            action={{ label: 'Retry', onClick: handleRetry }}
          />
        ) : filteredProducts.length === 0 ? (
          <EmptyState
            title="No products found"
            message={searchQuery
              ? `No products match "${searchQuery}" in ${categoryName}.`
              : `No products are available in ${categoryName} right now.`}
            action={{ label: 'Browse All Products', onClick: () => navigate('/shop') }}
          />
        ) : (
          <>
            <ProductCatalogSection
              categories={allCategories}
              products={filteredProducts}
              onAddToCart={addToCart}
              onViewDetails={(product) => navigate(`/products/${product.id}`)}
              showSort={true}
              loading={loading}
            />
            {hasMoreProducts && !loadingMore && (
              <div style={{ textAlign: 'center', marginTop: 'var(--space-8)' }}>
                <Button
                  variant="secondary"
                  size="lg"
                  onClick={handleLoadMore}
                  loading={loadingMore}
                >
                  {loadingMore ? 'Loading...' : 'Load More Products'}
                </Button>
              </div>
            )}
          </>
        )}
      </main>

      {basketOpen ? <button type="button" className="basket-overlay" aria-label="Dismiss basket overlay" onClick={() => setBasketOpen(false)} /> : null}
      <aside className={basketOpen ? 'basket-drawer open' : 'basket-drawer'} aria-live="polite" aria-hidden={!basketOpen} inert={!basketOpen}>
        <div className="basket-header">
          <div className="basket-heading">
            <PazuriBrand className="basket-brand" />
            <div>
              <span className="checkout-eyebrow">SHOPPING CART</span>
              <h3>Your Basket</h3>
            </div>
          </div>
          <button type="button" aria-label="Close basket" onClick={() => setBasketOpen(false)}><X size={18} /></button>
        </div>
        {cart.length === 0 ? (
          <div className="basket-empty">
            <p>Your basket is empty.</p>
            <button type="button" className="brand-action-button" onClick={() => setBasketOpen(false)}>Continue Shopping</button>
          </div>
        ) : (
          <>
            <div className="basket-items">
              {cart.map((item) => (
                <div key={item.id} className="basket-item">
                  <StorefrontImage className="basket-item-image" source={item.image_url || item.image} alt="" sizes="58px" loading="eager" />
                  <div className="basket-item-copy">
                    <h4>{item.name}</h4>
                    <p><span className="numeric">{formatKsh(getProductPricing(item).price)}</span> {item.unit || 'each'}</p>
                    {item.demo_only ? <span className="demo-cart-label">Demo item · not orderable</span> : null}
                    <div className="basket-controls">
                      <div className="quantity-box">
                        <button type="button" onClick={() => updateQuantity(item.id, -1)} aria-label={`Decrease quantity for ${item.name}`}><Minus size={14} /></button>
                        <span className="numeric">{item.quantity}</span>
                        <button type="button" onClick={() => updateQuantity(item.id, 1)} aria-label={`Increase quantity for ${item.name}`}><Plus size={14} /></button>
                      </div>
                      <button type="button" className="inline-remove" onClick={() => removeFromCart(item.id)}>Remove</button>
                    </div>
                  </div>
                  <strong className="basket-item-subtotal numeric">{formatKsh(getProductPricing(item).price * item.quantity)}</strong>
                </div>
              ))}
            </div>
            <div className="basket-summary">
              <div><span>Subtotal</span><strong className="numeric">{formatKsh(cartTotal)}</strong></div>
              <button type="button" className="clear-button" onClick={() => setCart([])}>Remove all</button>
            </div>
            <button type="button" className="checkout-button" onClick={() => { setBasketOpen(false); navigate('/#checkout'); }}>CHECKOUT</button>
            <button type="button" className="continue-shopping" onClick={() => setBasketOpen(false)}>Continue shopping</button>
          </>
        )}
      </aside>

      <ConfirmDialog
        isOpen={!!deleteConfirm}
        onClose={() => setDeleteConfirm(null)}
        onConfirm={() => {}}
        title="Remove Item"
        message={`Are you sure you want to remove ${deleteConfirm?.name} from your basket?`}
        confirmText="Remove"
        variant="danger"
      />
    </div>
  )
}