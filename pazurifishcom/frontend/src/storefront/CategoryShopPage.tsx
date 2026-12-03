import { useEffect, useState } from 'react'
import { Home, Minus, Plus, X, RotateCcw, Search, Filter, ChevronDown, Package, Tag, ShoppingCart } from 'lucide-react'
import { useNavigate, useParams } from 'react-router-dom'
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
import { Button, Input, Select, Badge, LoadingState, EmptyState, ProductCard, Modal, ConfirmDialog } from '../components/SharedComponents'

export default function CategoryShopPage() {
  const { categorySlug, servingSlug } = useParams()
  const navigate = useNavigate()
  const [products, setProducts] = useState<Product[]>([])
  const [categories, setCategories] = useState<HomepageCategory[]>(DEFAULT_SHOP_CATEGORIES)
  const [categoryName, setCategoryName] = useState(() =>
    DEFAULT_SHOP_CATEGORIES.find((category) => categorySlugFor(category.name) === categorySlug)?.name
      || (categorySlug ? categorySlug.split('-').map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ') : 'Shop'),
  )
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retryCount, setRetryCount] = useState(0)
  const [cart, setCart] = useState<CartItem[]>(() => {
    return readCartItems()
  })
  const [basketOpen, setBasketOpen] = useState(false)
  const [recentlyAddedId, setRecentlyAddedId] = useState<number | null>(null)
  const [pendingServingSlug, setPendingServingSlug] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [sortBy, setSortBy] = useState<'name' | 'price-low' | 'price-high'>('name')
  const [showOutOfStock, setShowOutOfStock] = useState(false)
  const [deleteConfirm, setDeleteConfirm] = useState<{ id: number; name: string } | null>(null)
  const [filterOpen, setFilterOpen] = useState(false)

  const handleRetry = () => {
    setRetryCount((c) => c + 1)
    setError('')
  }

  useEffect(() => {
    let active = true
    const load = async () => {
      setLoading(true)
      setError('')
      try {
        const [productPayload, categoryPayload] = await Promise.all([
          publicApi.products.list(),
          publicApi.categories.list(),
        ])
        if (!active) return

        const serverProducts = Array.isArray(productPayload.products) ? productPayload.products : []
        const categoryList = Array.isArray(categoryPayload.categories) ? categoryPayload.categories : []
        const shopCategories = getShopCategories(categoryList, true)
        const category = shopCategories.find((item) => categorySlugFor(item.name) === categorySlug)
        const resolvedName = category?.name || (categorySlug ? categorySlug.split('-').map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ') : 'Shop')

        setCategoryName(resolvedName)
        setProducts(serverProducts)
        setCategories(shopCategories)
      } catch (loadError) {
        if (!active) return
        console.error('Unable to load category products.', loadError)
        setError(loadError instanceof Error ? loadError.message : 'Unable to load this category.')
        setProducts([])
      } finally {
        if (active) setLoading(false)
      }
    }

    void load()
    return () => {
      active = false
    }
  }, [categorySlug, retryCount])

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

  const servingSizes = [
    { name: '1 Person', slug: '1-person', description: 'A simple individual meal.', image: '/images/categories/kitchen/grilled-tilapia.jpg' },
    { name: '2–3 People', slug: '2-3-people', description: 'Perfect for couples or small families.', image: '/images/categories/kitchen/fish-and-chips.jpg' },
    { name: '4–5 People', slug: '4-5-people', description: 'A generous meal for the whole table.', image: '/images/products/family-combo.jpg' },
    { name: '6–7 People', slug: '6-7-people', description: 'Shareable platters for larger groups.', image: '/images/products/kitchen-meal.jpg' },
  ]
  const selectedServing = servingSizes.find((size) => size.slug === servingSlug)
  const normalizedCategoryName = normalizeCategoryName(categoryName)
  const isKitchen = normalizedCategoryName.toLowerCase() === 'fish & craft kitchen'

  const filteredProducts = products.filter((product) => {
    if (normalizeCategoryName(product.category).toLowerCase() !== normalizedCategoryName.toLowerCase()) return false
    if (!isKitchen || !selectedServing) return true
    if (product.serving_sizes === undefined) return true
    return product.serving_sizes.includes(selectedServing.name)
  }).filter((product) => {
    if (searchQuery) {
      const query = searchQuery.toLowerCase()
      return product.name.toLowerCase().includes(query) || product.description.toLowerCase().includes(query)
    }
    return true
  }).filter((product) => {
    if (!showOutOfStock && (product.is_available === false || Number(product.stock_quantity ?? 0) <= 0)) return false
    return true
  }).sort((a, b) => {
    if (sortBy === 'name') return a.name.localeCompare(b.name)
    if (sortBy === 'price-low') return Number(a.price ?? a.selling_price ?? 0) - Number(b.price ?? b.selling_price ?? 0)
    if (sortBy === 'price-high') return Number(b.price ?? b.selling_price ?? 0) - Number(a.price ?? a.selling_price ?? 0)
    return 0
  })

  const hasActiveFilters = searchQuery || !showOutOfStock

  return (
    <div className="category-shop-page">
      <header className="detail-topbar">
        <button type="button" className="category-home-button" onClick={() => navigate('/')} aria-label="Pazuri Fish home">
          <Home size={21} aria-hidden="true" />
        </button>
        <button
          type="button"
          className="basket-button"
          onClick={() => setBasketOpen(true)}
          aria-label={`Open shopping basket with ${cartItemCount} items`}
        >
          <ShoppingCart className="cart-icon" size={22} strokeWidth={2} aria-hidden="true" />
          {cartItemCount > 0 && <span className="cart-count">{cartItemCount}</span>}
        </button>
      </header>

      <main className="category-shop-main">
        <nav className="shop-category-nav" aria-label="Product categories">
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
            {isKitchen && selectedServing && (
              <Button
                variant="ghost"
                size="sm"
                className="serving-change-button"
                onClick={() => navigate(`/shop/${categorySlugFor(categoryName)}`)}
              >
                Change serving size
              </Button>
            )}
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
        ) : isKitchen && !selectedServing ? (
          <section className="serving-selection" aria-labelledby="serving-selection-heading">
            <p className="section-kicker">Kitchen menu</p>
            <h2 id="serving-selection-heading">How many people are you serving?</h2>
            <div className="serving-size-grid">
              {servingSizes.map((size) => (
                <button
                  key={size.slug}
                  type="button"
                  className={`serving-size-card${pendingServingSlug === size.slug ? ' selected' : ''}`}
                  aria-pressed={pendingServingSlug === size.slug}
                  onClick={() => setPendingServingSlug(size.slug)}
                >
                  <img src={size.image} alt="" className="serving-size-image" loading="lazy" />
                  <div className="serving-size-copy">
                    <strong>{size.name}</strong>
                    <small>{size.description}</small>
                  </div>
                </button>
              ))}
            </div>
            <Button
              variant="primary"
              className="serving-next-button"
              disabled={!pendingServingSlug}
              onClick={() => pendingServingSlug && navigate(`/shop/kitchen/${pendingServingSlug}`)}
            >
              Next
            </Button>
          </section>
        ) : filteredProducts.length === 0 ? (
          <EmptyState
            title="No products found"
            message={isKitchen && selectedServing
              ? `No kitchen menu items are available for ${selectedServing.name} right now.`
              : searchQuery
                ? `No products match "${searchQuery}" in ${categoryName}.`
                : `No products are available in ${categoryName} right now.`}
            action={isKitchen && selectedServing
              ? { label: 'Change Serving Size', onClick: () => navigate(`/shop/${categorySlugFor(categoryName)}`) }
              : { label: 'Browse All Products', onClick: () => navigate('/') }}
          />
        ) : (
          <div className="category-product-grid">
            {filteredProducts.map((product) => {
              const { price: currentPrice, originalPrice = 0 } = getProductPricing(product)
              const discount = originalPrice > currentPrice && originalPrice > 0
                ? Math.round((1 - currentPrice / originalPrice) * 100)
                : 0
              const isOutOfStock = product.is_available === false || Number(product.stock_quantity ?? 0) <= 0

              return (
                <ProductCard
                  key={product.id}
                  image={localImage(product.image_url || product.image, FALLBACK_PRODUCT_IMAGE)}
                  name={product.name}
                  description={product.description}
                  price={currentPrice}
                  originalPrice={originalPrice > currentPrice ? originalPrice : undefined}
                  discount={discount > 0 ? discount : undefined}
                  badge={product.featured ? 'Featured' : undefined}
                  onAddToCart={() => addToCart(product)}
                  onViewDetails={() => navigate(`/products/${product.id}`)}
                  addingToCart={recentlyAddedId === product.id}
                  outOfStock={isOutOfStock}
                />
              )
            })}
          </div>
        )}
      </main>

      {basketOpen ? <button type="button" className="basket-overlay" aria-label="Dismiss basket overlay" onClick={() => setBasketOpen(false)} /> : null}
      <aside className={basketOpen ? 'basket-drawer open' : 'basket-drawer'} aria-live="polite">
        <div className="basket-header">
          <h3>Your basket</h3>
          <button type="button" aria-label="Close basket" onClick={() => setBasketOpen(false)}><X size={18} /></button>
        </div>
        {cart.length === 0 ? (
          <EmptyState
            title="Your basket is empty"
            message="Add some fresh fish to get started"
            action={{ label: 'Continue Shopping', onClick: () => setBasketOpen(false) }}
          />
        ) : (
          <>
            <div className="basket-items">
              {cart.map((item) => (
                <div key={item.id} className="basket-item">
                  <StorefrontImage className="basket-item-image" source={item.image_url || item.image} alt="" sizes="58px" loading="eager" />
                  <div className="basket-item-copy">
                    <h4>{item.name}</h4>
                    <p>{formatKsh(getProductPricing(item).price)} each</p>
                    {item.demo_only ? <span className="demo-cart-label">Demo item · not orderable</span> : null}
                  </div>
                  <div className="basket-controls">
                    <div className="quantity-box">
                      <button type="button" onClick={() => updateQuantity(item.id, -1)} aria-label={`Decrease quantity for ${item.name}`}><Minus size={14} /></button>
                      <span>{item.quantity}</span>
                      <button type="button" onClick={() => updateQuantity(item.id, 1)} aria-label={`Increase quantity for ${item.name}`}><Plus size={14} /></button>
                    </div>
                    <button type="button" className="inline-remove" onClick={() => removeFromCart(item.id)}>Remove</button>
                  </div>
                </div>
              ))}
            </div>
            <div className="basket-summary">
              <div><span>Subtotal</span><strong>{formatKsh(cartTotal)}</strong></div>
            </div>
            <Button variant="primary" size="lg" fullWidth onClick={() => { setBasketOpen(false); navigate('/#checkout'); }}>Checkout</Button>
            <Button variant="secondary" size="lg" fullWidth onClick={() => setBasketOpen(false)}>Continue Shopping</Button>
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