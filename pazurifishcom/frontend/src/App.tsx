import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type FormEvent, forwardRef } from 'react'
import {
  ArrowRight,
  ChevronRight,
  ChevronLeft,
  Home,
  MapPin,
  Phone,
  Minus,
  PackageCheck,
  Plus,
  Search,
  ShieldCheck,
  ShoppingBasket,
  Truck,
  X,
  Menu,
  ChevronDown,
  RotateCcw,
  LayoutDashboard,
  Package,
  Tag,
  ShoppingBag,
  ShoppingCart,
  Users,
  Gift,
  Settings,
  BarChart2,
  Edit,
  Trash2,
  Eye,
  ChevronUp,
  ArrowLeft,
  LogOut,
  Download,
  Upload,
  DollarSign,
  Award,
  CreditCard,
  Clock,
  AlertCircle,
  CheckCircle,
  XCircle,
  RefreshCw,
  Filter,
  Calendar,
  Star,
  MoreHorizontal,
  Image,
  LogOut as LogOutIcon,
  Loader2,
  HelpCircle,
  Lock,
  Unlock,
  Zap,
  Trophy,
  ArrowUpRight,
  CircleCheck,
  CircleDot,
  ListChecks,
} from 'lucide-react'
import { FaFacebookF, FaInstagram, FaTiktok } from 'react-icons/fa6'
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import './App.css'
import PazuriBrand from './components/PazuriBrand/PazuriBrand.jsx'
import {
  Button,
  Input,
  Select,
  Textarea,
  Badge,
  Card,
  Modal,
  ConfirmDialog,
  LoadingState,
  EmptyState,
  ProductCard,
  PageHeader,
  Container,
  Section,
  Table,
  PaymentSuccessAnimation,
  CheckoutPrintingAnimation,
} from './components/SharedComponents'
import {
  apiUrl,
  categorySlugFor,
  clearApiCache,
  DEFAULT_SHOP_CATEGORIES,
  FALLBACK_PRODUCT_IMAGE,
  formatKsh,
  formatInteger,
  formatPercentage,
  getProductPricing,
  getShopCategories,
  CART_STORAGE_KEY,
  normalizeCartItems,
  readCartItems,
  writeCartItems,
  localImage,
  StorefrontImage,
  publicApi,
  authApi,
  adminApi,
  customerApi,
  loyaltyApi,
  type CartItem,
  type Category,
  type HeroContent,
  type HomepageCategory,
  type LoyaltyAccount,
  type LoyaltySettings,
  type LoyaltyTerms,
  type LoyaltyTransaction,
  type Offer,
  type Product,
  normalizeCategoryName,
} from './storefront/shared'
import { formatKenyanPhone, normalizeKenyanPhone, toKenyanNationalInput } from './lib/phone'

const LazyCategoryShopPage = lazy(() => import('./storefront/CategoryShopPage'))
const LazyLoyaltyPage = lazy(() => import('./storefront/LoyaltyPage'))

const HERO_SLIDES: Array<{
  image_url: string;
  intro: string;
  heading: string;
  description: string;
}> = [
  {
    image_url: '/images/products/fresh-fish.jpg',
    intro: 'Sourced from Lake Victoria',
    heading: 'Fresh delivery every day',
    description: 'Order your fresh fish online and enjoy convenient delivery straight to your doorstep.',
  },
  {
    image_url: '/images/categories/combos/family-feast.jpg',
    intro: 'Sourced from Lake Victoria',
    heading: 'Fresh delivery every day',
    description: 'Order your fresh fish online and enjoy convenient delivery straight to your doorstep.',
  },
  {
    image_url: '/images/categories/kitchen/grilled-tilapia.jpg',
    intro: 'Sourced from Lake Victoria',
    heading: 'Fresh delivery every day',
    description: 'Order your fresh fish online and enjoy convenient delivery straight to your doorstep.',
  },
  {
    image_url: '/images/categories/drinks/tropical-cooler.jpg',
    intro: 'Sourced from Lake Victoria',
    heading: 'Fresh delivery every day',
    description: 'Order your fresh fish online and enjoy convenient delivery straight to your doorstep.',
  },
  {
    image_url: '/images/products/fish-cuts.jpg',
    intro: 'Sourced from Lake Victoria',
    heading: 'Fresh delivery every day',
    description: 'Order your fresh fish online and enjoy convenient delivery straight to your doorstep.',
  },
  {
    image_url: '/images/products/fish-and-chips.jpg',
    intro: 'Sourced from Lake Victoria',
    heading: 'Fresh delivery every day',
    description: 'Order your fresh fish online and enjoy convenient delivery straight to your doorstep.',
  },
];

const defaultHero = {
  intro: 'Sourced from Lake Victoria',
  heading: 'Fresh delivery every day',
  description: 'Order your fresh fish online and enjoy convenient delivery straight to your doorstep.',
  image_url: '/images/products/fresh-fish.jpg',
};

function StorefrontPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { pathname, hash } = location
  const [selectedCategory, setSelectedCategory] = useState<Category>('All Products')
  const [showAllProducts, setShowAllProducts] = useState(false)
  const [query, setQuery] = useState('')
  const [basketOpen, setBasketOpen] = useState(false)
  const [heroIndex, setHeroIndex] = useState(0)
  const [offers, setOffers] = useState<Offer[]>([])
  const [deals, setDeals] = useState<any[]>([])
  const [products, setProducts] = useState<Product[]>([])
  const [productsLoading, setProductsLoading] = useState(true)
  const [productsError, setProductsError] = useState(false)
  const [heroSlides, setHeroSlides] = useState<typeof HERO_SLIDES>(HERO_SLIDES)
  const [heroSwipeStart, setHeroSwipeStart] = useState<number | null>(null)
  const [homepageCategories, setHomepageCategories] = useState<HomepageCategory[]>(DEFAULT_SHOP_CATEGORIES)
  const [businessPhone, setBusinessPhone] = useState('+254792198117')
  const [cart, setCart] = useState<CartItem[]>(() => {
    return readCartItems()
  })
  const [checkoutOpen, setCheckoutOpen] = useState(false)
  const [checkoutForm, setCheckoutForm] = useState({ full_name: '', phone: '', location: '', instructions: '' })
  const [checkoutSubmitting, setCheckoutSubmitting] = useState(false)
  const [checkoutError, setCheckoutError] = useState('')
  const [checkoutLoyalty, setCheckoutLoyalty] = useState<{
    account: LoyaltyAccount
    customerPhone: string
    settings: LoyaltySettings
  } | null>(null)
  const [checkoutLoyaltyToken, setCheckoutLoyaltyToken] = useState('')
  const [checkoutLoyaltyLoading, setCheckoutLoyaltyLoading] = useState(false)
  const [checkoutLoyaltyError, setCheckoutLoyaltyError] = useState('')
  const [pointsToRedeem, setPointsToRedeem] = useState('')
  const [paymentSuccess, setPaymentSuccess] = useState<{
    show: boolean
    status?: 'pending' | 'success' | 'error'
    orderNumber?: string
    trackingNumber?: string
    items?: Array<{ name: string; quantity: number; price: number }>
    total?: number
    discount?: number
    paymentStatus?: string
    paymentMethod?: string
    deliveryFee?: number
    subtotal?: number
    createdAt?: string
    customerName?: string
    customerPhone?: string
  }>({ show: false })
  const [recentlyAddedId, setRecentlyAddedId] = useState<number | null>(null)
  const featuredProductsRef = useRef<HTMLDivElement>(null)
  const checkoutIdempotencyRef = useRef('')
  const [productsRetryCount, setProductsRetryCount] = useState(0)

  const handleProductsRetry = () => {
    clearApiCache()
    setProductsError(false)
    setProductsRetryCount((c) => c + 1)
  }

  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  const hero = heroSlides[heroIndex] ?? defaultHero

  // Target ~6 seconds per slide for slower, premium feel
  const HERO_INTERVAL = 6000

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

  useEffect(() => {
    if (location.state?.openCart) {
      setBasketOpen(true)
      navigate(`${pathname}${hash}`, { replace: true, state: null })
    }
  }, [hash, location.state, navigate, pathname])

  useEffect(() => {
    const showBasket = () => setBasketOpen(true)
    window.addEventListener('pazuri:open-cart', showBasket)
    return () => window.removeEventListener('pazuri:open-cart', showBasket)
  }, [])

  useEffect(() => {
    if (heroSlides.length < 2) return
    const motionPreference = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    let sliderTimer = 0
    const updateTimer = () => {
      window.clearInterval(sliderTimer)
      if (motionPreference?.matches) return
      sliderTimer = window.setInterval(() => {
        setHeroIndex((current) => (current + 1) % heroSlides.length)
      }, HERO_INTERVAL)
    }
    updateTimer()
    motionPreference?.addEventListener('change', updateTimer)

    return () => {
      window.clearInterval(sliderTimer)
      motionPreference?.removeEventListener('change', updateTimer)
    }
  }, [heroSlides.length, HERO_INTERVAL])

  useEffect(() => {
    if (window.location.hash === '#basket' || window.location.hash === '#checkout') setBasketOpen(true)
    if (window.location.hash === '#checkout') setCheckoutOpen(true)
  }, [])

  useEffect(() => {
    if (hash === '#categories') {
      window.requestAnimationFrame(() => {
        document.getElementById('categories')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      })
    }
  }, [hash])

  useEffect(() => {
    if (!checkoutOpen) return
    let active = true
    const token = localStorage.getItem('pazuri-loyalty-token') || ''
    setCheckoutLoyaltyToken(token)
    setCheckoutLoyalty(null)
    setCheckoutLoyaltyError('')
    setPointsToRedeem('')
    if (!token) {
      setCheckoutLoyaltyLoading(false)
      return
    }

    setCheckoutLoyaltyLoading(true)
    Promise.all([customerApi.me(token), loyaltyApi.settings.get()])
      .then(([customerResponse, settingsResponse]) => {
        if (!active) return
        if (!customerResponse.loyalty) {
          setCheckoutLoyaltyError('No active rewards account is linked to this sign-in.')
          return
        }
        setCheckoutLoyalty({
          account: customerResponse.loyalty,
          customerPhone: customerResponse.customer.phone,
          settings: settingsResponse.settings,
        })
      })
      .catch((error: unknown) => {
        if (active) setCheckoutLoyaltyError(error instanceof Error ? error.message : 'Unable to load your rewards balance.')
      })
      .finally(() => {
        if (active) setCheckoutLoyaltyLoading(false)
      })

    return () => { active = false }
  }, [checkoutOpen])

  useEffect(() => {
    const loadContent = async () => {
      setProductsLoading(true)
      const results = await Promise.allSettled([
        publicApi.products.list(),
        publicApi.hero.get(),
        publicApi.offers.list(),
        publicApi.categories.homepage(),
        publicApi.deals.list(),
        publicApi.settings.get(),
      ])
      const [productsResult, heroResult, offersResult, categoriesResult, dealsResult, settingsResult] = results
      if (productsResult.status === 'fulfilled') {
        if (Array.isArray(productsResult.value.products)) {
          setProducts(productsResult.value.products)
          setProductsError(false)
        } else {
          console.error('Product API returned an unexpected response shape.')
          setProductsError(true)
        }
      } else {
        console.error('Unable to load storefront products.', productsResult.reason)
        setProductsError(true)
      }
      setProductsLoading(false)

      if (heroResult.status === 'fulfilled') {
        const slides = Array.isArray(heroResult.value.slides)
          ? heroResult.value.slides
          : heroResult.value.hero
            ? [heroResult.value.hero]
            : []
        const returnedSlides = slides.filter((slide) => slide && slide.image_url)
        if (returnedSlides.length > 0) {
          const mappedSlides = returnedSlides.map((slide: any) => ({
            image_url: slide.image_url,
            intro: slide.subtitle || 'Sourced from Lake Victoria',
            heading: slide.title || 'Fresh delivery every day',
            description: slide.description || 'Order your fresh fish online and enjoy convenient delivery straight to your doorstep.',
          }))
          setHeroSlides(mappedSlides)
        } else {
          setHeroSlides(HERO_SLIDES)
        }
      } else {
        console.error('Unable to load homepage hero content.', heroResult.reason)
        setHeroSlides(HERO_SLIDES)
      }

      if (offersResult.status === 'fulfilled') {
        const activeOffers = Array.isArray(offersResult.value.offers)
          ? offersResult.value.offers.filter((offer) => offer.id !== 0 && offer.is_published !== false)
          : []
        setOffers(activeOffers)
      } else {
        console.error('Unable to load active offers.', offersResult.reason)
        setOffers([])
      }

      if (categoriesResult.status === 'fulfilled') {
        const categories = Array.isArray(categoriesResult.value.categories) ? categoriesResult.value.categories : []
        setHomepageCategories(getShopCategories(categories))
      } else {
        console.error('Unable to load homepage categories.', categoriesResult.reason)
        setHomepageCategories(DEFAULT_SHOP_CATEGORIES)
      }

      if (dealsResult.status === 'fulfilled') {
        setDeals(Array.isArray(dealsResult.value.deals) ? dealsResult.value.deals : [])
      } else {
        console.error('Unable to load active deals.', dealsResult.reason)
        setDeals([])
      }

      if (settingsResult.status === 'fulfilled') {
        const settings = settingsResult.value?.settings
        const configuredPhone = String(settings?.contact_phone || '').trim()
        if (configuredPhone) setBusinessPhone(configuredPhone)
      }
    }

    void loadContent()
  }, [productsRetryCount])

  const liveOfferCards = useMemo(() => offers.flatMap((offer) => {
    const product = products.find((item) => item.id === offer.product_id)
    const promoPrice = Number(offer.promo_price ?? 0)
    const originalPrice = Number(offer.original_price ?? 0)
    if (!product || product.demo_only || promoPrice <= 0 || originalPrice <= promoPrice) return []
    return [{ ...offer, product, demo_only: false }]
  }), [offers, products])

  const offerCards = useMemo(() => liveOfferCards.slice(0, 4), [liveOfferCards])

  const featuredProducts = useMemo(() => {
    const featuredOrder = ['fresh whole tilapia', 'fresh nile perch', 'tilapia fillet', 'family fish combo']
    return products
      .filter((product) => !product.demo_only && product.is_available !== false && Number(product.stock_quantity ?? 0) > 0)
      .sort((left, right) => {
        const leftIndex = featuredOrder.indexOf(left.name.toLowerCase())
        const rightIndex = featuredOrder.indexOf(right.name.toLowerCase())
        return (leftIndex < 0 ? featuredOrder.length : leftIndex) - (rightIndex < 0 ? featuredOrder.length : rightIndex)
      })
      .slice(0, 4)
  }, [products])

  const visibleProducts = useMemo(() => {
    const catalog = showAllProducts || query.trim() || selectedCategory !== 'All Products' ? products : featuredProducts
    return catalog.filter((product) => {
      const matchesCategory = selectedCategory === 'All Products' || normalizeCategoryName(product.category) === selectedCategory
      const haystack = `${product.name} ${product.description} ${product.category}`.toLowerCase()
      const matchesQuery = haystack.includes(query.toLowerCase())
      return matchesCategory && matchesQuery
    })
  }, [featuredProducts, products, query, selectedCategory, showAllProducts])

  useEffect(() => {
    const cards = featuredProductsRef.current?.querySelectorAll<HTMLElement>('.featured-product-row')
    if (!cards) return

    if (typeof IntersectionObserver === 'undefined') {
      cards.forEach((card) => card.classList.add('is-visible'))
      return
    }

    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return
        entry.target.classList.add('is-visible')
        observer.unobserve(entry.target)
      })
    }, { threshold: 0.12 })
    cards.forEach((card) => observer.observe(card))

    return () => observer.disconnect()
  }, [visibleProducts])

  const subtotal = useMemo(() => cart.reduce((sum, item) => sum + getProductPricing(item).price * item.quantity, 0), [cart])
  const totalItems = cart.reduce((sum, item) => sum + item.quantity, 0)
  const hasDemoCartItems = cart.some((item) => item.demo_only)
  const loyaltyPointValue = Number(checkoutLoyalty?.settings.point_value_kes || 0)
  const loyaltyMinimumPoints = Number(checkoutLoyalty?.settings.min_redemption_points || 0)
  const loyaltyMaximumPercent = Number(checkoutLoyalty?.settings.max_redemption_percent || 0)
  const loyaltyMaximumPoints = checkoutLoyalty && loyaltyPointValue > 0
    ? Math.min(
      checkoutLoyalty.account.available_points,
      Math.floor((subtotal * loyaltyMaximumPercent / 100) / loyaltyPointValue),
    )
    : 0
  const parsedPointsToRedeem = pointsToRedeem ? Number(pointsToRedeem) : 0
  const pointsToRedeemIsValid = Number.isSafeInteger(parsedPointsToRedeem)
    && parsedPointsToRedeem >= 0
    && (parsedPointsToRedeem === 0 || parsedPointsToRedeem >= loyaltyMinimumPoints)
    && parsedPointsToRedeem <= loyaltyMaximumPoints
  const loyaltyDiscount = pointsToRedeemIsValid ? parsedPointsToRedeem * loyaltyPointValue : 0
  const checkoutPhoneMatchesLoyalty = Boolean(
    checkoutLoyalty
    && normalizeKenyanPhone(checkoutForm.phone)
    && normalizeKenyanPhone(checkoutForm.phone) === normalizeKenyanPhone(checkoutLoyalty.customerPhone),
  )

  const addToCart = (product: Product) => {
    const stockAvailable = Number(product.stock_quantity ?? 0)
    const existingQty = cart.find((item) => item.id === product.id)?.quantity ?? 0
    if (product.is_available === false || stockAvailable <= 0) {
      window.alert(`${product.name} is currently unavailable.`)
      return
    }
    if (existingQty >= stockAvailable) {
      window.alert(`Only ${stockAvailable} units of ${product.name} are available.`)
      return
    }

    setBasketOpen(true)
    setCart((current) => {
      const existing = current.find((item) => item.id === product.id)
      if (existing) {
        return current.map((item) => (item.id === product.id ? { ...item, quantity: item.quantity + 1 } : item))
      }
      return [...current, { ...product, quantity: 1, price: getProductPricing(product).price, image: localImage(product.image_url || product.image) }]
    })
    setRecentlyAddedId(product.id)
    window.setTimeout(() => setRecentlyAddedId((current) => current === product.id ? null : current), 1400)
  }

  const updateQuantity = (productId: number, delta: number) => {
    setCart((current) =>
      current.flatMap((item) => {
        if (item.id !== productId) return [item]
        const nextQuantity = item.quantity + delta
        if (nextQuantity <= 0) return []
        if (Number(item.stock_quantity ?? 0) > 0 && nextQuantity > Number(item.stock_quantity)) return [item]
        return [{ ...item, quantity: nextQuantity }]
      }),
    )
  }

  const removeFromCart = (productId: number) => {
    setCart((current) => current.filter((item) => item.id !== productId))
  }

  const clearCart = () => setCart([])

  const handleCheckoutSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (checkoutSubmitting || !checkoutForm.full_name.trim() || !checkoutForm.phone.trim()) return
    if (cart.length === 0) return
    if (cart.some((item) => item.demo_only)) {
      setCheckoutError('Demo items are for presentation only. Remove them before placing an order.')
      return
    }
    const normalizedPhone = normalizeKenyanPhone(checkoutForm.phone)
    if (!normalizedPhone) {
      setCheckoutError('Enter a valid Kenyan mobile number.')
      return
    }
    if (pointsToRedeem && !pointsToRedeemIsValid) {
      const message = parsedPointsToRedeem > loyaltyMaximumPoints
        ? `Enter no more than ${loyaltyMaximumPoints.toLocaleString()} points.`
        : `Redeem at least ${loyaltyMinimumPoints.toLocaleString()} points or leave this field empty.`
      setCheckoutError(message)
      return
    }
    if (parsedPointsToRedeem > 0 && (!checkoutLoyaltyToken || !checkoutLoyalty || !checkoutPhoneMatchesLoyalty)) {
      setCheckoutError('Sign in and use the phone number linked to your rewards account to redeem points.')
      return
    }

    setCheckoutSubmitting(true)
    setCheckoutError('')
    setPaymentSuccess({ show: true, status: 'pending' })
    if (!checkoutIdempotencyRef.current) {
      checkoutIdempotencyRef.current = typeof crypto !== 'undefined' && crypto.randomUUID
        ? crypto.randomUUID()
        : `checkout-${Date.now()}-${cart.length}`
    }
    try {
      const payload = await publicApi.orders.create({
        idempotency_key: checkoutIdempotencyRef.current,
        items: cart.map((item) => ({ product_id: item.id, quantity: item.quantity })),
        delivery_area: checkoutForm.location || 'Nairobi',
        customer: {
          name: checkoutForm.full_name,
          phone: normalizedPhone,
          address: checkoutForm.location,
          location: checkoutForm.location,
          instructions: checkoutForm.instructions,
        },
        ...(parsedPointsToRedeem > 0 ? { loyalty_points: parsedPointsToRedeem } : {}),
      }, checkoutLoyaltyToken || undefined)

      const order = payload.order
      const orderItems = order.items.map((item) => ({
        name: item.product_name,
        quantity: item.quantity,
        price: item.unit_price,
      }))

      setCart([])
      checkoutIdempotencyRef.current = ''
      setCheckoutOpen(false)
      setCheckoutForm({ full_name: '', phone: '', location: '', instructions: '' })
      setBasketOpen(false)
      setPaymentSuccess({
        show: true,
        status: 'success',
        orderNumber: order.order_number,
        trackingNumber: order.tracking_number,
        items: orderItems,
        total: order.total,
        discount: order.discount,
        paymentStatus: order.payment_status,
        paymentMethod: 'To be confirmed',
        subtotal: order.subtotal,
        deliveryFee: order.delivery_fee,
        createdAt: order.created_at,
        customerName: order.customer_name,
        customerPhone: order.customer_phone,
      })
    } catch (error) {
      setPaymentSuccess({ show: false })
      setCheckoutOpen(true)
      setBasketOpen(true)
      setCheckoutError(error instanceof Error ? error.message : 'Unable to complete order.')
    } finally {
      setCheckoutSubmitting(false)
    }
  }

  return (
    <div className="site-shell" id="top">
      <header className="topbar storefront-topbar">
        <a className="brand-block" href="#top" aria-label="Pazuri Fish home">
          <PazuriBrand />
        </a>

        <nav className="main-nav" aria-label="Primary navigation" ref={menuRef}>
          <div className="menu-dropdown" role="menubar">
            <button
              type="button"
              className="menu-button"
              aria-label="Open menu"
              aria-expanded={menuOpen}
              aria-haspopup="true"
              onClick={() => setMenuOpen(!menuOpen)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault()
                  setMenuOpen(!menuOpen)
                }
              }}
            >
              <Menu size={20} strokeWidth={2} />
              <span>MENU</span>
              <ChevronDown size={16} className={menuOpen ? 'rotate-180' : ''} />
            </button>
            {menuOpen && (
              <div className="menu-dropdown-panel" role="menu" onKeyDown={(event) => {
                if (event.key === 'Escape') setMenuOpen(false)
              }}>
                {homepageCategories.map((category) => (
                  <Link
                    key={category.name}
                    to={`/shop/${categorySlugFor(category.name)}`}
                    className="menu-dropdown-item"
                    role="menuitem"
                    onClick={() => setMenuOpen(false)}
                  >
                    <PackageCheck size={16} />
                    <span>{category.name}</span>
                  </Link>
                ))}
              </div>
            )}
          </div>
        </nav>

        <label className="header-search">
          <Search size={16} />
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search products" aria-label="Search products" />
        </label>

        <button type="button" aria-label="Open shopping cart" className="basket-button" onClick={() => setBasketOpen(true)}>
          <ShoppingCart className="cart-icon" size={23} strokeWidth={2} aria-hidden="true" />
          {totalItems > 0 ? <span className="cart-count" aria-label={`${totalItems} items in basket`}>{totalItems}</span> : null}
        </button>
      </header>

      <main>
        <section className="hero-section freshco-hero" onTouchStart={(event) => setHeroSwipeStart(event.touches[0]?.clientX ?? null)} onTouchEnd={(event) => {
          if (heroSwipeStart === null) return
          const end = event.changedTouches[0]?.clientX ?? heroSwipeStart
          const distance = end - heroSwipeStart
          if (Math.abs(distance) > 45) setHeroIndex((current) => distance < 0 ? (current + 1) % heroSlides.length : (current - 1 + heroSlides.length) % heroSlides.length)
          setHeroSwipeStart(null)
        }}>
          <div className="hero-copy freshco-hero-copy">
            <p className="hero-animated-line hero-line-one">
              {hero.intro.split(' ').map((word, index) => (
                <span key={`${word}-${index}`} style={{ animationDelay: `${index * 90}ms` }}>{word}</span>
              ))}
            </p>
            <h1 className="hero-animated-line hero-line-two">
              {hero.heading.split(' ').map((word, index) => (
                <span key={`${word}-${index}`} style={{ animationDelay: `${700 + index * 90}ms` }}>{word}</span>
              ))}
            </h1>
            <p className="hero-animated-line hero-line-three">
              {hero.description.split(' ').map((word, index) => (
                <span key={`${word}-${index}`} style={{ animationDelay: `${1400 + index * 50}ms` }}>{word}</span>
              ))}
            </p>
          </div>
          <div className="freshco-hero-images" aria-label="Pazuri Fish hero slideshow">
            {heroSlides.map((slide, index) => (
              <StorefrontImage
                key={`${slide.image_url}-${index}`}
                className={index === heroIndex ? 'hero-slide active' : 'hero-slide'}
                source={localImage(slide.image_url, '/images/hero-seafood.png')}
                alt={index === heroIndex ? 'Fresh seafood from Pazuri Fish' : ''}
                fallback="/images/hero-seafood.png"
                loading={index === 0 ? 'eager' : 'lazy'}
                fetchPriority={index === 0 ? 'high' : 'auto'}
                sizes="100vw"
              />
            ))}
          </div>
        </section>

        {/* CATEGORY GRID - Redesigned */}
        <section className="category-grid-section" id="categories" aria-label="Product categories">
          <div className="category-grid-heading">
            <h2>Categories</h2>
          </div>
          <div className="category-grid">
            {homepageCategories.map((category) => (
              <button
                key={category.name}
                type="button"
                className="category-grid-card"
                onClick={() => navigate(`/shop/${categorySlugFor(category.name)}`)}
              >
                <StorefrontImage
                  source={category.image_url || products.find((product) => product.category.toLowerCase() === category.name.toLowerCase())?.image_url}
                  alt=""
                  aria-hidden="true"
                  fallback={defaultHero.image_url}
                  sizes="(max-width: 760px) 45vw, (max-width: 980px) 23vw, 25vw"
                />
                <div className="category-grid-card-content">
                  <span className="category-grid-card-name">{category.name}</span>
                  <ChevronRight size={16} className="category-grid-card-arrow" />
                </div>
              </button>
            ))}
          </div>
        </section>

        {/* OFFERS SECTION - Redesigned */}
        <section className="offers-section-redesigned" id="offers" aria-label="Promotions">
          <div className="offers-section-heading" style={{ marginBottom: '16px' }}>
            <h2>Offers</h2>
          </div>
          {offerCards.length > 0 ? (
            <article className="offers-banner" aria-labelledby="offers-banner-heading">
              <StorefrontImage
                className="offers-banner-image"
                source={offerCards[0].image_url || offerCards[0].product?.image_url}
                alt=""
                aria-hidden="true"
                fallback={defaultHero.image_url}
                sizes="100vw"
              />
              <div className="offers-banner-content">
                <span className="offers-banner-kicker">{offerCards[0].badge || 'SPECIAL OFFER'}</span>
                <h2 id="offers-banner-heading">{offerCards[0].title || offerCards[0].product?.name}</h2>
                <p>{offerCards[0].description}</p>
                {offerCards[0].discount_value > 0 ? (
                  <p className="percentage numeric-text">SAVE {formatPercentage(offerCards[0].discount_value)}</p>
                ) : offerCards[0].original_price > offerCards[0].promo_price ? (
                  <p className="percentage numeric-text">
                    SAVE {formatPercentage(Math.round((1 - offerCards[0].promo_price / offerCards[0].original_price) * 100))}
                  </p>
                ) : null}
                <button
                  type="button"
                  className="offers-banner-btn"
                  onClick={() => addToCart(offerCards[0].product!)}
                >
                  {recentlyAddedId === offerCards[0].product?.id ? 'Added to Basket' : 'Add to Cart'}
                  <ShoppingBasket size={14} />
                </button>
              </div>
            </article>
          ) : (
            <div className="offers-banner" style={{ background: 'linear-gradient(135deg, var(--navy) 0%, #0d2c41 100%)', minHeight: '280px', display: 'flex', alignItems: 'center', justifyContent: 'center', textAlign: 'center', padding: '40px 24px' }}>
              <div>
                <span className="offers-banner-kicker" style={{ background: 'var(--yellow)', color: 'var(--navy)' }}>COMING SOON</span>
                <h2 style={{ margin: '16px 0', color: '#fff', fontSize: 'clamp(1.75rem, 5vw, 2.5rem)' }}>Special Offers</h2>
                <p style={{ color: 'rgba(255,255,255,0.85)', marginBottom: '24px' }}>Check back soon for exclusive deals and promotions.</p>
              </div>
            </div>
          )}
        </section>

        {/* FEATURED PRODUCTS SECTION - Redesigned */}
        <section id="shop" className="featured-section-redesigned">
          <div className="featured-section-heading">
            <h2>Featured Products</h2>
            <button type="button" className="featured-view-all-btn" onClick={() => {
              setSelectedCategory('All Products')
              setQuery('')
              setShowAllProducts((showAll) => !showAll)
            }}>
              {showAllProducts ? 'Show Featured' : 'View All'} <ArrowRight size={15} />
            </button>
          </div>

          {productsLoading ? (
            <div className="empty-state" role="status" style={{ textAlign: 'center', padding: '60px 24px' }}>
              <p>Loading products…</p>
            </div>
          ) : productsError ? (
            <div className="empty-state" role="alert" style={{ textAlign: 'center', padding: '60px 24px' }}>
              <p>Products are temporarily unavailable. Please try again.</p>
              <button type="button" className="brand-action-button" onClick={handleProductsRetry}>Try again</button>
            </div>
          ) : visibleProducts.length === 0 ? (
            <div className="empty-state" style={{ textAlign: 'center', padding: '60px 24px', color: 'var(--secondary)' }}>
              <p style={{ margin: '0 0 16px', fontSize: '1.1rem' }}>No products match your search just yet.</p>
              <button type="button" className="brand-action-button" onClick={() => { setQuery(''); setShowAllProducts(false) }}>Clear Search</button>
            </div>
          ) : (
            <div className="featured-products-grid" ref={featuredProductsRef}>
              {visibleProducts.map((product) => {
                const productOffer = liveOfferCards.find((offer) => offer.product.id === product.id)
                const pricing = getProductPricing(product)
                const currentPrice = productOffer ? Number(productOffer.promo_price ?? pricing.price) : pricing.price
                const originalPrice = Number(productOffer?.original_price ?? pricing.originalPrice ?? 0)
                const discount = originalPrice > currentPrice
                  ? Math.round((1 - currentPrice / originalPrice) * 100)
                  : 0
                const isOutOfStock = product.is_available === false || Number(product.stock_quantity ?? 0) <= 0

                return (
                  <article key={product.id} className="featured-product-card-new">
                    <div className="featured-product-image-wrap">
                      <button
                        type="button"
                        className="product-image-button"
                        onClick={() => navigate(`/products/${product.id}`)}
                        aria-label={`View ${product.name}`}
                        style={{ width: '100%', height: '100%', padding: 0, border: 0, background: 'transparent' }}
                      >
                        <StorefrontImage
                          source={product.image_url || product.image}
                          alt={product.name}
                          fallback={defaultHero.image_url}
                          sizes="(max-width: 760px) 45vw, (max-width: 980px) 23vw, 25vw"
                        />
                      </button>
                      {discount > 0 && (
                        <span className="featured-product-badge">{discount}% OFF</span>
                      )}
                    </div>
                    <div className="featured-product-info-new">
                      <h3 className="featured-product-name">{product.name}</h3>
                      <p className="featured-product-desc">{product.description}</p>
                      <div className="featured-product-price-row">
                        <strong className="featured-product-price">{formatKsh(currentPrice)}</strong>
                        {originalPrice > currentPrice && <del className="featured-product-original-price">{formatKsh(originalPrice)}</del>}
                        {discount > 0 && <span className="featured-product-discount">{discount}% off</span>}
                      </div>
                      <button
                        type="button"
                        className="featured-product-add-btn"
                        onClick={() => addToCart(product)}
                        disabled={isOutOfStock}
                      >
                        {recentlyAddedId === product.id ? 'Added to Basket' : 'Add to Cart'}
                        <ShoppingBasket size={15} />
                      </button>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </section>

        {/* DEALS SECTION - Redesigned */}
        <section className="deals-section-redesigned" aria-label="Deals of the Week">
          <div className="deals-section-heading">
            <h2>Deals of the Week</h2>
          </div>
          <div className="deals-list-new">
            {deals.slice(0, 4).map((deal, index) => {
              const product = products.find((item) => deal.product_ids?.includes(item.id)) || products.find((item) => item.category === 'Combos') || products[0]
              const promoPrice = Number(deal.deal_price ?? 0)
              const originalPrice = Number(deal.original_price ?? product?.price ?? product?.selling_price ?? 0)
              const discount = originalPrice > promoPrice && promoPrice > 0
                ? Math.round((1 - promoPrice / originalPrice) * 100)
                : 0
              const displayPrice = promoPrice > 0 ? promoPrice : originalPrice

              return (
                <article className="deal-card-new" key={`${deal.id}-${index}`}>
                  <div className="deal-card-image">
                    <StorefrontImage
                      source={deal.image_url || product?.image_url || product?.image}
                      alt={deal.title || product?.name || 'Pazuri deal'}
                      fallback="/images/products/family-combo.jpg"
                      sizes="100px"
                    />
                  </div>
                  <div className="deal-card-info">
                    {discount > 0 && <span className="deal-badge">SAVE {discount}%</span>}
                    <h3 className="deal-card-name">{deal.title || product?.name || 'Pazuri deal'}</h3>
                    <p className="deal-card-desc">{deal.description || product?.description || ''}</p>
                    <div className="deal-card-price-row">
                      <strong className="deal-card-price">{formatKsh(displayPrice)}</strong>
                      {originalPrice > displayPrice && <del className="deal-card-original-price">{formatKsh(originalPrice)}</del>}
                      {discount > 0 && <span className="deal-card-discount">{discount}% off</span>}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="deal-card-add-btn"
                    onClick={() => addToCart({ ...product, price: displayPrice, selling_price: displayPrice })}
                    disabled={product?.is_available === false || Number(product?.stock_quantity ?? 0) <= 0}
                  >
                    <ShoppingBasket size={16} strokeWidth={2} />
                  </button>
                </article>
              )
            })}
            {deals.length === 0 && (
              <div style={{ gridColumn: '1 / -1', textAlign: 'center', padding: '40px 24px', color: 'var(--secondary)' }}>
                <p style={{ margin: '0 0 16px' }}>No deals available at the moment.</p>
                <a href="#shop" style={{ color: 'var(--blue)', fontWeight: '700' }}>Browse Products</a>
              </div>
            )}
          </div>
        </section>

        {/* BOTTOM PROMO SECTION - Redesigned */}
        <section className="bottom-promo-redesigned" aria-label="Ready to check out">
          <StorefrontImage
            className="bottom-promo-image"
            source="/images/products/family-combo.jpg"
            alt=""
            aria-hidden="true"
            fallback={defaultHero.image_url}
            sizes="(max-width: 760px) 70vw, 40vw"
          />
          <div className="bottom-promo-content">
            <p className="bottom-promo-kicker">FRESH DELIVERY EVERY DAY</p>
            <h2>Ready to Check Out?</h2>
            <p>Order your fresh fish online and enjoy convenient delivery straight to your doorstep.</p>
            <a href="/shop" className="bottom-promo-btn">
              Shop Now <ArrowRight size={15} />
            </a>
          </div>
        </section>
      </main>

      <footer className="site-footer freshco-footer" id="contact">
        <div className="footer-brand"><a className="brand-block" href="#top"><PazuriBrand /></a><p>Fresh Delivery Every Day</p></div>
        <div className="footer-links"><h4>Explore</h4><ul><li><a href="/">Home</a></li><li><a href="/shop">Shop</a></li><li><a href="/loyalty">My Rewards</a></li><li><a href="/categories">Categories</a></li><li><a href="#offers">Offers</a></li></ul></div>
        <div className="footer-contact"><h4>Contact</h4><ul><li><Phone size={15} /><a className="phone-number" href={`tel:${normalizeKenyanPhone(businessPhone) || businessPhone}`}>{formatKenyanPhone(businessPhone)}</a></li><li><MapPin size={15} /><span>Soleri Apartments, Shop No. 3, Maboko Road, Langata, Nairobi</span></li></ul></div>
        <div className="footer-actions"><h4>Follow Us</h4><div className="social-links"><a href="https://www.tiktok.com" target="_blank" rel="noreferrer" aria-label="TikTok"><FaTiktok aria-hidden="true" /></a><a href="https://www.facebook.com" target="_blank" rel="noreferrer" aria-label="Facebook"><FaFacebookF aria-hidden="true" /></a><a href="https://www.instagram.com" target="_blank" rel="noreferrer" aria-label="Instagram"><FaInstagram aria-hidden="true" /></a></div></div>
        <div className="copyright-bar"><span>© <span className="year-value">2026</span> Pazuri Fish. All rights reserved.</span><div><a href="#privacy">Privacy Policy</a><a href="#terms">Terms and Conditions</a></div></div>
      </footer>

      {basketOpen ? <button type="button" className="basket-overlay" aria-label="Dismiss basket overlay" onClick={() => setBasketOpen(false)} /> : null}
      <aside className={basketOpen ? 'basket-drawer open' : 'basket-drawer'} id="basket" aria-live="polite">
        <div className="basket-header">
          <h3>Your basket</h3>
          <button type="button" aria-label="Close basket" onClick={() => setBasketOpen(false)}><X size={18} /></button>
        </div>

        {cart.length === 0 ? (
          <div className="basket-empty"><p>Your basket is empty.</p><button type="button" className="brand-action-button" onClick={() => setBasketOpen(false)}>Continue Shopping</button></div>
        ) : (
          <>
            <div className="basket-items">
              {cart.map((item) => (
                <div key={item.id} className="basket-item">
                  <StorefrontImage className="basket-item-image" source={item.image_url || item.image} alt="" sizes="58px" loading="eager" />
                  <div>
                    <h4>{item.name}</h4>
                    <p><span className="numeric">{formatKsh(getProductPricing(item).price)}</span> each</p>
                    {item.demo_only ? <span className="demo-cart-label">Demo item · not orderable</span> : null}
                  </div>
                  <div className="basket-controls">
                    <div className="quantity-box">
                      <button type="button" onClick={() => updateQuantity(item.id, -1)} aria-label={`Decrease quantity for ${item.name}`}><Minus size={14} /></button>
                      <span className="numeric">{item.quantity}</span>
                      <button type="button" onClick={() => updateQuantity(item.id, 1)} aria-label={`Increase quantity for ${item.name}`}><Plus size={14} /></button>
                    </div>
                    <button type="button" className="inline-remove" onClick={() => removeFromCart(item.id)}>Remove</button>
                  </div>
                </div>
              ))}
            </div>

            <div className="basket-summary">
              <div><span>Subtotal</span><strong className="numeric">{formatKsh(subtotal)}</strong></div>
              <button type="button" className="clear-button" onClick={clearCart}>Remove all</button>
            </div>
            <button type="button" className="checkout-button" onClick={() => setCheckoutOpen(true)}>CHECKOUT</button>
            <button type="button" className="continue-shopping" onClick={() => setBasketOpen(false)}>Continue shopping</button>
          </>
        )}
      </aside>

      {checkoutOpen ? (
        <div className="checkout-modal-backdrop" onClick={() => setCheckoutOpen(false)}>
          <div className="checkout-modal" onClick={(event) => event.stopPropagation()}>
            <div className="basket-header">
              <h3>Checkout</h3>
              <button type="button" aria-label="Close checkout" onClick={() => setCheckoutOpen(false)}><X size={18} /></button>
            </div>

            <form onSubmit={handleCheckoutSubmit} className="checkout-form">
              <div className="checkout-order-items" aria-label="Items in your order">
                {cart.map((item) => (
                  <div className="checkout-order-item" key={item.id}>
                    <StorefrontImage source={item.image_url || item.image} alt="" sizes="42px" loading="eager" />
                    <span>{item.name} · <span className="numeric">{formatKsh(getProductPricing(item).price)}</span> each × <span className="numeric">{item.quantity}</span></span>
                    <strong className="numeric">{formatKsh(getProductPricing(item).price * item.quantity)}</strong>
                  </div>
                ))}
              </div>
              <label>
                <span>Full name</span>
                <input autoComplete="name" required value={checkoutForm.full_name} onChange={(event) => { setCheckoutError(''); setCheckoutForm({ ...checkoutForm, full_name: event.target.value }) }} />
              </label>
              <label>
                <span>Mobile phone number</span>
                <div className="phone-input-wrapper">
                  <span className="phone-prefix">🇰🇪 +254</span>
                  <input aria-label="Mobile phone number" type="tel" inputMode="numeric" autoComplete="tel" required value={checkoutForm.phone} onChange={(event) => { setCheckoutError(''); setCheckoutForm({ ...checkoutForm, phone: toKenyanNationalInput(event.target.value) }) }} />
                </div>
              </label>
              <label>
                <span>Delivery location</span>
                <input autoComplete="street-address" required value={checkoutForm.location} onChange={(event) => { setCheckoutError(''); setCheckoutForm({ ...checkoutForm, location: event.target.value }) }} placeholder="Langata, Nairobi" />
              </label>
              <label>
                <span>Additional order instructions</span>
                <textarea value={checkoutForm.instructions} onChange={(event) => setCheckoutForm({ ...checkoutForm, instructions: event.target.value })} rows={4} />
              </label>
              <section className="checkout-loyalty" aria-label="Rewards points">
                <h4>Use rewards points</h4>
                {checkoutLoyaltyLoading ? <p role="status">Loading rewards balance…</p> : checkoutLoyalty ? (
                  <>
                    <p>You have <strong className="numeric">{checkoutLoyalty.account.available_points.toLocaleString()}</strong> points. Each point is worth {formatKsh(loyaltyPointValue)}.</p>
                    <label>
                      <span>Points to redeem (up to {loyaltyMaximumPoints.toLocaleString()})</span>
                      <input
                        type="number"
                        inputMode="numeric"
                        min="0"
                        max={loyaltyMaximumPoints}
                        step="1"
                        value={pointsToRedeem}
                        disabled={!checkoutLoyalty.settings.programme_active || loyaltyMaximumPoints === 0}
                        onChange={(event) => { setCheckoutError(''); setPointsToRedeem(event.target.value) }}
                      />
                    </label>
                    {!checkoutPhoneMatchesLoyalty && checkoutForm.phone && (
                      <p className="checkout-error" role="status">Use the same phone number registered to your rewards account.</p>
                    )}
                    {loyaltyDiscount > 0 && <p className="checkout-summary-row"><span>Rewards discount</span><strong className="numeric">−{formatKsh(loyaltyDiscount)}</strong></p>}
                  </>
                ) : (
                  <p>
                    {checkoutLoyaltyError || <><Link to="/loyalty">Sign in to your rewards account</Link> to redeem points.</>}
                  </p>
                )}
              </section>
              <div className="checkout-summary-row"><span>Subtotal</span><strong className="numeric">{formatKsh(subtotal)}</strong></div>
              <div className="checkout-summary-row"><span>Delivery fee</span><strong>To be confirmed</strong></div>
              <div className="checkout-summary-row checkout-total-row"><span>Total before delivery</span><strong className="numeric">{formatKsh(Math.max(0, subtotal - loyaltyDiscount))}</strong></div>
              <p className="checkout-payment-note">Delivery charges and available payment methods are confirmed by our team after the order is placed. The total shown excludes any delivery fee.</p>
              {hasDemoCartItems ? <p className="checkout-error" role="alert">Demo items are for presentation only. Remove them before placing an order.</p> : null}
              {checkoutError ? <p className="checkout-error" role="alert">{checkoutError}</p> : null}
              <button type="submit" className="primary-button" disabled={checkoutSubmitting || hasDemoCartItems}>{checkoutSubmitting ? 'Placing order…' : 'Place Order'}</button>
            </form>
          </div>
        </div>
      ) : null}

      {/* Checkout Printing Animation */}
      {paymentSuccess.show && (
        <CheckoutPrintingAnimation
          status={paymentSuccess.status === 'success' ? 'success' : paymentSuccess.status === 'error' ? 'error' : 'processing'}
          orderNumber={paymentSuccess.orderNumber}
          orderItems={paymentSuccess.items}
          orderTotal={paymentSuccess.total}
          orderDiscount={paymentSuccess.discount}
          orderSubtotal={paymentSuccess.subtotal}
          deliveryFee={paymentSuccess.deliveryFee}
          trackingNumber={paymentSuccess.trackingNumber}
          paymentStatus={paymentSuccess.paymentStatus}
          paymentMethod={paymentSuccess.paymentMethod}
          createdAt={paymentSuccess.createdAt}
          customerName={paymentSuccess.customerName}
          customerPhone={paymentSuccess.customerPhone}
          onContinueShopping={() => {
            setPaymentSuccess({ show: false })
            navigate('/')
          }}
          onViewOrder={() => {
            setPaymentSuccess({ show: false })
            if (paymentSuccess.trackingNumber || paymentSuccess.orderNumber) {
              navigate(`/track/${encodeURIComponent(paymentSuccess.trackingNumber || paymentSuccess.orderNumber || '')}`)
            }
          }}
          onPrint={() => window.print()}
          showContinueShopping={true}
          showViewOrder={true}
          showPrint={true}
        />
      )}

    </div>
  )
}

function MobileBottomNavigation() {
  const navigate = useNavigate()
  const { pathname, hash } = useLocation()
  const [cartCount, setCartCount] = useState(() => {
    return readCartItems().reduce((total, item) => total + Number(item.quantity || 0), 0)
  })

  useEffect(() => {
    const updateCount = (event: Event) => {
      const detail = (event as CustomEvent<number>).detail
      if (Number.isFinite(detail)) setCartCount(detail)
    }
    window.addEventListener('pazuri:cartchange', updateCount)
    return () => window.removeEventListener('pazuri:cartchange', updateCount)
  }, [])

  if (pathname.startsWith('/admin')) return null
  const openCart = () => {
    if (pathname === '/') {
      window.dispatchEvent(new Event('pazuri:open-cart'))
    } else {
      navigate('/', { state: { openCart: true } })
    }
  }

  return (
    <nav className="mobile-nav" aria-label="Mobile navigation">
      <button type="button" className={`mobile-link${pathname === '/' && !hash ? ' active' : ''}`} aria-current={pathname === '/' && !hash ? 'page' : undefined} onClick={() => navigate('/')}>
        <Home size={22} /><span>Home</span>
      </button>
      <button type="button" className={`mobile-link${pathname.startsWith('/shop') || pathname.startsWith('/products/') ? ' active' : ''}`} aria-current={pathname.startsWith('/shop') ? 'page' : undefined} onClick={() => navigate('/shop/raw-fish-butchery')}>
        <Package size={22} /><span>Shop</span>
      </button>
      <button type="button" className="mobile-link" onClick={openCart}>
        <ShoppingCart className="cart-icon" size={22} strokeWidth={2} aria-hidden="true" />
        <span>Cart</span>
        {cartCount > 0 && <span className="cart-count">{cartCount}</span>}
      </button>
      <button type="button" className={`mobile-link${pathname === '/loyalty' ? ' active' : ''}`} aria-current={pathname === '/loyalty' ? 'page' : undefined} onClick={() => navigate('/loyalty')}>
        <Gift size={22} /><span>Rewards</span>
      </button>
      <button type="button" className={`mobile-link${pathname === '/' && hash === '#categories' ? ' active' : ''}`} aria-current={pathname === '/' && hash === '#categories' ? 'page' : undefined} onClick={() => navigate('/#categories')}>
        <Tag size={22} /><span>Categories</span>
      </button>
    </nav>
  )
}

function AdminLoginPage() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setLoading(true)
    setError('')

    try {
      const payload = await authApi.login(email, password)
      if (payload.token) localStorage.setItem('pazuri-admin-token', payload.token)
      navigate('/admin/dashboard')
    } catch (submissionError) {
      setError(submissionError instanceof Error ? submissionError.message : 'Unable to sign in.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="admin-login-shell">
      <div className="admin-login-visual">
        <div className="admin-login-overlay" />
        <div className="admin-login-content">
          <div className="brand-block admin-login-brand"><PazuriBrand iconSize={64} light /></div>
          <p className="admin-login-kicker">Lake Victoria fresh supply</p>
          <h1>Fresh fish operations, managed with clarity.</h1>
        </div>
      </div>

      <div className="admin-login-form">
        <div className="admin-login-card">
          <div className="brand-block admin-login-brand-small"><PazuriBrand iconSize={48} /></div>
          <h2>Admin Login</h2>
          <form onSubmit={handleSubmit} className="admin-login-form">
            <div className="form-group">
              <label htmlFor="admin-email" className="form-label">Email</label>
              <input
                id="admin-email"
                type="email"
                className="form-input form-input-md"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="admin@pazurifish.local"
                required
                autoComplete="email"
              />
            </div>
            <div className="form-group">
              <label htmlFor="admin-password" className="form-label">Password</label>
              <div className="input-wrapper">
                <input
                  id="admin-password"
                  type={showPassword ? 'text' : 'password'}
                  className="form-input form-input-md"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="Enter your password"
                  required
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  className="input-wrapper-icon-button"
                  onClick={() => setShowPassword((current) => !current)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? <Eye size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>
            {error && <p className="form-error" role="alert">{error}</p>}
            <Button type="submit" fullWidth size="lg" loading={loading}>
              {loading ? 'Signing in...' : 'Sign In'}
            </Button>
          </form>
          <p className="text-center text-tertiary mt-4 text-sm">
            Need an account? <button type="button" onClick={() => navigate('/admin/register')} className="text-primary font-medium hover:underline">Create one</button>
          </p>
        </div>
      </div>
    </div>
  )
}

function OverviewSection() {
  const [stats, setStats] = useState({
    revenue: 0,
    orders: 0,
    completed: 0,
    pending: 0,
    totalProducts: 0,
    totalCategories: 0,
    activeOffers: 0,
    activeDeals: 0,
    lowStock: 0,
    outOfStock: 0,
  })

  useEffect(() => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return

    const load = async () => {
      try {
        const [ordersRes, productsRes, categoriesRes, offersRes, dealsRes] = await Promise.all([
          adminApi.orders.list(token),
          adminApi.products.list(token),
          adminApi.categories.list(token),
          adminApi.offers.list(token),
          publicApi.deals.list(),
        ])
        const orders = ordersRes.orders || []
        const products = productsRes.products || []
        const categories = categoriesRes.categories || []
        const offers = offersRes.offers || []
        const deals = dealsRes.deals || []

        setStats({
          revenue: orders.filter((order: { order_status: string }) => order.order_status !== 'CANCELLED').reduce((sum: number, order: { total: number }) => sum + Number(order.total || 0), 0),
          orders: orders.length,
          completed: orders.filter((order: { order_status: string }) => order.order_status === 'COMPLETED').length,
          pending: orders.filter((order: { order_status: string }) => ['PENDING_CONFIRMATION', 'PENDING'].includes(order.order_status)).length,
          totalProducts: products.length,
          totalCategories: categories.length,
          activeOffers: offers.filter((offer: { is_published: boolean }) => offer.is_published).length,
          activeDeals: deals.filter((deal: { is_active: boolean }) => deal.is_active).length,
          lowStock: products.filter((product: { stock_quantity: number; minimum_stock: number }) => Number(product.stock_quantity) <= Number(product.minimum_stock || 0)).length,
          outOfStock: products.filter((product: { stock_quantity: number }) => Number(product.stock_quantity) <= 0).length,
        })
      } catch {
        setStats({ revenue: 0, orders: 0, completed: 0, pending: 0, totalProducts: 0, totalCategories: 0, activeOffers: 0, activeDeals: 0, lowStock: 0, outOfStock: 0 })
      }
    }

    load()
  }, [])

  return (
    <div className="section">
      <div className="page-header">
        <div className="page-header-content">
          <p className="section-kicker">Dashboard</p>
          <h1 className="page-title">Overview</h1>
          <p className="page-subtitle">Track your business performance at a glance</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => window.location.reload()}>
            <RotateCcw size={16} /> Refresh
          </button>
        </div>
      </div>

      <div className="admin-grid">
        <div className="stat-card">
          <div className="stat-card-icon orange">
            <DollarSign size={24} />
          </div>
          <div className="stat-card-content">
            <span className="stat-card-label">Total Revenue</span>
            <strong className="stat-card-value">{formatKsh(stats.revenue)}</strong>
            <span className="stat-card-trend positive">+12.5% vs last month</span>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-card-icon">
            <Package size={24} />
          </div>
          <div className="stat-card-content">
            <span className="stat-card-label">Total Orders</span>
            <strong className="stat-card-value">{stats.orders.toLocaleString()}</strong>
            <span className="stat-card-trend positive">+8.2% vs last month</span>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-card-icon success">
            <CheckCircle size={24} />
          </div>
          <div className="stat-card-content">
            <span className="stat-card-label">Completed Orders</span>
            <strong className="stat-card-value">{stats.completed.toLocaleString()}</strong>
            <span className="stat-card-trend positive">+5.1% vs last month</span>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-card-icon warning">
            <Clock size={24} />
          </div>
          <div className="stat-card-content">
            <span className="stat-card-label">Pending Orders</span>
            <strong className="stat-card-value">{stats.pending.toLocaleString()}</strong>
            <span className="stat-card-trend negative">-2.3% vs last month</span>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-card-icon">
            <Package size={24} />
          </div>
          <div className="stat-card-content">
            <span className="stat-card-label">Total Products</span>
            <strong className="stat-card-value">{stats.totalProducts.toLocaleString()}</strong>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-card-icon">
            <Tag size={24} />
          </div>
          <div className="stat-card-content">
            <span className="stat-card-label">Total Categories</span>
            <strong className="stat-card-value">{stats.totalCategories.toLocaleString()}</strong>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-card-icon orange">
            <Star size={24} />
          </div>
          <div className="stat-card-content">
            <span className="stat-card-label">Active Offers</span>
            <strong className="stat-card-value">{stats.activeOffers.toLocaleString()}</strong>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-card-icon">
            <Star size={24} />
          </div>
          <div className="stat-card-content">
            <span className="stat-card-label">Active Deals</span>
            <strong className="stat-card-value">{stats.activeDeals.toLocaleString()}</strong>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-card-icon warning">
            <AlertCircle size={24} />
          </div>
          <div className="stat-card-content">
            <span className="stat-card-label">Low Stock Products</span>
            <strong className="stat-card-value">{stats.lowStock.toLocaleString()}</strong>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-card-icon warning">
            <XCircle size={24} />
          </div>
          <div className="stat-card-content">
            <span className="stat-card-label">Out of Stock Products</span>
            <strong className="stat-card-value">{stats.outOfStock.toLocaleString()}</strong>
          </div>
        </div>
      </div>

      <div className="dashboard-section">
        <div className="dashboard-section-header">
          <h2 className="dashboard-section-title">Sales Overview</h2>
          <span className="dashboard-section-action">View all</span>
        </div>
        <div className="chart-placeholder">
          <span>Sales chart placeholder - connect to analytics API</span>
        </div>
      </div>

      <div className="dashboard-section">
        <div className="dashboard-section-header">
          <h2 className="dashboard-section-title">Quick Stats</h2>
        </div>
        <div className="quick-stats">
          <div className="quick-stat">
            <div className="quick-stat-icon">
              <Users size={20} />
            </div>
            <div className="quick-stat-content">
              <span className="quick-stat-label">Total Customers</span>
              <strong className="quick-stat-value">—</strong>
            </div>
          </div>
          <div className="quick-stat">
            <div className="quick-stat-icon orange">
              <Package size={20} />
            </div>
            <div className="quick-stat-content">
              <span className="quick-stat-label">Products Sold</span>
              <strong className="quick-stat-value">—</strong>
            </div>
          </div>
          <div className="quick-stat">
            <div className="quick-stat-icon success">
              <CheckCircle size={20} />
            </div>
            <div className="quick-stat-content">
              <span className="quick-stat-label">Conversion Rate</span>
              <strong className="quick-stat-value">—</strong>
            </div>
          </div>
          <div className="quick-stat">
            <div className="quick-stat-icon warning">
              <Clock size={20} />
            </div>
            <div className="quick-stat-content">
              <span className="quick-stat-label">Avg Order Value</span>
              <strong className="quick-stat-value">{stats.orders > 0 ? formatKsh(Math.round(stats.revenue / stats.orders)) : '—'}</strong>
            </div>
          </div>
        </div>
      </div>

      <div className="dashboard-section">
        <div className="dashboard-section-header">
          <h2 className="dashboard-section-title">Recent Orders</h2>
          <span className="dashboard-section-action">View all</span>
        </div>
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead>
              <tr>
                <th>Order #</th>
                <th>Customer</th>
                <th>Total</th>
                <th>Payment</th>
                <th>Status</th>
                <th>Date</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td colSpan={7} style={{ textAlign: 'center', padding: '48px', color: 'var(--color-text-tertiary)' }}>
                  No recent orders
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
function ProductsSection() {
  const [products, setProducts] = useState<Product[]>([])
  const [categories, setCategories] = useState<HomepageCategory[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [selectedCategory, setSelectedCategory] = useState('Fish Butchery')
  const [search, setSearch] = useState('')
  const [editing, setEditing] = useState<Product | null>(null)
  const [form, setForm] = useState({
    name: '',
    description: '',
    specifications: '',
    category: 'Fish Butchery',
    selling_price: '',
    discount_price: '',
    unit: 'per kg',
    image_url: '',
    stock_quantity: '0',
    minimum_stock: '0',
    is_available: true,
    featured: false,
    status: 'Active',
    sku: '',
    serving_sizes: [] as string[],
    custom_category: '',
  })

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) throw new Error('Administrator session is missing.')
    const headers = { Authorization: `Bearer ${token}` }
    const [productRes, categoryRes] = await Promise.all([
      fetch(apiUrl('admin/products'), { headers }),
      fetch(apiUrl('admin/categories'), { headers }),
    ])
    const [productPayload, categoryPayload] = await Promise.all([
      productRes.json().catch(() => ({})),
      categoryRes.json().catch(() => ({})),
    ])
    if (!productRes.ok) throw new Error(productPayload.error || 'Unable to load products.')
    if (!categoryRes.ok) throw new Error(categoryPayload.error || 'Unable to load categories.')
    setProducts(Array.isArray(productPayload.products) ? productPayload.products : [])
    setCategories(Array.isArray(categoryPayload.categories) ? categoryPayload.categories : [])
    setError('')
  }

  useEffect(() => {
    load()
      .catch((loadError: unknown) => setError(loadError instanceof Error ? loadError.message : 'Unable to load product data.'))
      .finally(() => setLoading(false))
  }, [])

  const reset = () => {
    setEditing(null)
    setForm({
      name: '',
      description: '',
      specifications: '',
      category: categories[0]?.name || 'Fish Butchery',
      selling_price: '',
      discount_price: '',
      unit: 'per kg',
      image_url: '',
      stock_quantity: '0',
      minimum_stock: '0',
      is_available: true,
      featured: false,
      status: 'Active',
      sku: '',
      serving_sizes: [],
      custom_category: '',
    })
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setError('Administrator session is missing.')
      return
    }
    let category = form.category
    try {
      if (category === 'Other') {
        category = form.custom_category.trim()
        if (!category) throw new Error('Enter a custom category name.')
        const categoryResponse = await fetch(apiUrl('admin/categories'), {
          method: 'POST',
          headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: category, is_active: true, show_on_homepage: true, display_order: categories.length }),
        })
        const categoryPayload = await categoryResponse.json().catch(() => ({}))
        if (!categoryResponse.ok) throw new Error(categoryPayload.error || 'Unable to create the custom category.')
      }
      const payload = {
        ...form,
        category,
        selling_price: Number(form.selling_price),
        stock_quantity: Number(form.stock_quantity),
        minimum_stock: Number(form.minimum_stock),
      }

      const response = await fetch(apiUrl(editing ? `products/${editing.id}` : 'products'), {
        method: editing ? 'PUT' : 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      const responsePayload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(responsePayload.error || 'Unable to save product.')
      reset()
      await load()
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : 'Unable to save product.')
    }
  }

  const remove = async (productId: number) => {
    if (!window.confirm('Delete this product?')) return
    setError('')
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setError('Administrator session is missing.')
      return
    }
    try {
      const response = await fetch(apiUrl(`products/${productId}`), { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Unable to delete product.')
      await load()
    } catch (removeError) {
      setError(removeError instanceof Error ? removeError.message : 'Unable to delete product.')
    }
  }

  const handleServingSizesChange = (event: React.ChangeEvent<HTMLTextAreaElement>) => {
    setForm((current) => ({
      ...current,
      serving_sizes: event.target.value.split('\n').filter(Boolean),
    }))
  }

  const filteredProducts = products
    .filter((product) => product.category === selectedCategory)
    .filter((product) => `${product.name} ${product.description}`.toLowerCase().includes(search.toLowerCase()))

  return (
    <div className="section">
      <div className="page-header">
        <div className="page-header-content">
          <p className="section-kicker">Products</p>
          <h1 className="page-title">Product Management</h1>
          <p className="page-subtitle">Manage your product catalog, inventory, and pricing</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-primary" onClick={() => {
            setEditing(null)
            setForm({
              name: '',
              description: '',
              specifications: '',
              category: categories[0]?.name || 'Fish Butchery',
              selling_price: '',
              discount_price: '',
              unit: 'per kg',
              image_url: '',
              stock_quantity: '0',
              minimum_stock: '0',
              is_available: true,
              featured: false,
              status: 'Active',
              sku: '',
              serving_sizes: [],
              custom_category: '',
            })
            setEditing(null)
          }}>
            <Plus size={18} />
            Add Product
          </button>
        </div>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      {loading && <p role="status">Loading products…</p>}

      <div className="dashboard-card" style={{ marginBottom: 'var(--space-6)' }}>
        <div className="flex flex-wrap gap-4 items-center" style={{ padding: 'var(--space-5) var(--space-6)', borderBottom: '1px solid var(--color-border-light)' }}>
          <h3 className="text-lg font-medium">Product Categories</h3>
          <div className="shop-category-nav" aria-label="Product categories" style={{ flex: 1 }}>
            {['Fish Butchery', 'Combos', 'Drinks', 'Kitchen', 'Other', ...categories.filter((c) => !['Fish Butchery', 'Combos', 'Drinks', 'Kitchen', 'Other'].includes(c.name)).map((c) => c.name)].map((categoryName) => (
              <button
                key={categoryName}
                type="button"
                className={selectedCategory === categoryName ? 'btn btn-accent' : 'btn btn-secondary'}
                onClick={() => setSelectedCategory(categoryName)}
              >
                {categoryName}
              </button>
            ))}
          </div>
          <div className="form-group" style={{ flex: '1 1 280px' }}>
            <label className="form-label">Search Products</label>
            <div className="flex gap-2">
              <Search size={18} className="text-tertiary" style={{ marginTop: 'var(--space-4)' }} />
              <input
                type="search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search products..."
                className="form-input form-input-md flex-1"
              />
            </div>
          </div>
        </div>
      </div>

      <div className="dashboard-card">
        <div style={{ padding: 'var(--space-5) var(--space-6)', borderBottom: '1px solid var(--color-border-light)' }}>
          <h3 className="text-lg font-medium">{editing ? 'Edit Product' : 'Add Product'}</h3>
        </div>
        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-2 gap-4" style={{ padding: 'var(--space-6)' }}>
          <div className="form-group">
            <label className="form-label">Name *</label>
            <input type="text" className="form-input form-input-md" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          </div>
          <div className="form-group">
            <label className="form-label">Category *</label>
            <select className="form-select form-input-md" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
              {categories.map((category) => <option key={category.id} value={category.name}>{category.name}</option>)}
            </select>
          </div>
          {form.category === 'Other' && (
            <div className="form-group">
              <label className="form-label">Custom Category Name *</label>
              <input type="text" className="form-input form-input-md" value={form.custom_category} onChange={(e) => setForm({ ...form, custom_category: e.target.value })} required />
            </div>
          )}
          <div className="form-group md:col-span-2">
            <label className="form-label">Description *</label>
            <textarea rows={3} className="form-textarea" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} required />
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Specifications</label>
            <textarea rows={2} className="form-textarea" value={form.specifications} onChange={(e) => setForm({ ...form, specifications: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">SKU</label>
            <input type="text" className="form-input form-input-md" value={form.sku} onChange={(e) => setForm({ ...form, sku: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Price (KSh) *</label>
            <input type="number" min="0" className="form-input form-input-md" value={form.selling_price} onChange={(e) => setForm({ ...form, selling_price: e.target.value })} required />
          </div>
          <div className="form-group">
            <label className="form-label">Discount Price (optional)</label>
            <input type="number" min="0" className="form-input form-input-md" value={form.discount_price} onChange={(e) => setForm({ ...form, discount_price: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Unit *</label>
            <input type="text" className="form-input form-input-md" value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} required />
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Product Image</label>
            <div className="flex gap-2 flex-wrap">
              {form.image_url && <img src={localImage(form.image_url)} alt="Preview" className="h-32 w-auto object-cover rounded-lg" />}
              <label className="btn btn-secondary">
                <Upload size={18} />
                Upload Image
                <input type="file" accept="image/*" className="sr-only" onChange={(event) => {
                  const file = event.target.files?.[0]
                  if (file) void uploadAdminImage(file).then((url) => setForm((current) => ({ ...current, image_url: url }))).catch((error) => window.alert(error instanceof Error ? error.message : 'Upload failed'))
                }} />
              </label>
            </div>
          </div>
          <div className="form-group">
            <label className="form-label">Stock Quantity</label>
            <input type="number" min="0" className="form-input form-input-md" value={form.stock_quantity} onChange={(e) => setForm({ ...form, stock_quantity: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Minimum Stock</label>
            <input type="number" min="0" className="form-input form-input-md" value={form.minimum_stock} onChange={(e) => setForm({ ...form, minimum_stock: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Availability</label>
            <select className="form-select form-input-md" value={form.is_available ? 'yes' : 'no'} onChange={(e) => setForm({ ...form, is_available: e.target.value === 'yes' })}>
              <option value="yes">Available</option>
              <option value="no">Unavailable</option>
            </select>
          </div>
          <div className="form-group">
            <label className="form-label">Status</label>
            <select className="form-select form-input-md" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
              <option value="Active">Active</option>
              <option value="Draft">Draft</option>
              <option value="Out of Stock">Out of Stock</option>
            </select>
          </div>
          <div className="form-group">
            <label className="form-label">Featured Product</label>
            <select className="form-select form-input-md" value={form.featured ? 'yes' : 'no'} onChange={(e) => setForm({ ...form, featured: e.target.value === 'yes' })}>
              <option value="no">No</option>
              <option value="yes">Yes</option>
            </select>
          </div>
          {form.category === 'Kitchen' && (
            <div className="form-group md:col-span-2">
              <label className="form-label">Serving Sizes (one per line)</label>
              <textarea rows={4} className="form-textarea" value={String(form.serving_sizes || []).join('\n')} onChange={handleServingSizesChange} />
            </div>
          )}
          <div className="form-group md:col-span-2 flex justify-end gap-3 pt-4 border-t">
            {editing && <button type="button" className="btn btn-secondary" onClick={reset}>Cancel</button>}
            <button type="submit" className="btn btn-primary">{editing ? 'Save Product' : 'Create Product'}</button>
          </div>
        </form>
      </div>

      <div className="dashboard-card mt-6">
        <div style={{ padding: 'var(--space-5) var(--space-6)', borderBottom: '1px solid var(--color-border-light)' }}>
          <h3 className="text-lg font-medium">{selectedCategory} Products</h3>
        </div>
        {filteredProducts.length === 0 ? (
          <div className="empty-state" style={{ padding: 'var(--space-12) var(--space-6)' }}>
            <p className="text-tertiary">No products found in this category.</p>
          </div>
        ) : (
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr className="table-header">
                  <th className="table-th">Image</th>
                  <th className="table-th">Name</th>
                  <th className="table-th">Category</th>
                  <th className="table-th">Price</th>
                  <th className="table-th">Stock</th>
                  <th className="table-th">Status</th>
                  <th className="table-th">Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredProducts.map((product) => (
                  <tr key={product.id} className="table-row table-row-hover">
                    <td className="table-td">
                      <img src={localImage(product.image_url || product.image)} alt="" width="60" height="60" className="rounded-lg object-cover" />
                    </td>
                    <td className="table-td"><span className="font-medium">{product.name}</span></td>
                    <td className="table-td"><span className="badge badge-primary">{product.category}</span></td>
                    <td className="table-td numeric">{formatKsh(Number(product.selling_price || product.price || 0))}</td>
                    <td className="table-td">
                      <span className={product.stock_quantity <= (product.minimum_stock || 0) && product.is_available ? 'text-warning font-medium' : ''}>
                        {product.stock_quantity}
                        {product.stock_quantity <= (product.minimum_stock || 0) && product.is_available && <span className="badge badge-warning ml-1">Low</span>}
                      </span>
                    </td>
                    <td className="table-td">
                      <span className={`badge ${product.is_available ? 'badge-success' : 'badge-neutral'}`}>{product.status}</span>
                    </td>
                    <td className="table-td">
                      <div className="table-actions">
                        <button className="table-action-btn" onClick={() => {
                          setEditing(product)
                          setForm({
                            name: product.name,
                            description: product.description,
                            specifications: product.specifications || '',
                            category: product.category,
                            selling_price: String(product.selling_price || product.price || 0),
                            discount_price: product.discount_price == null ? '' : String(product.discount_price),
                            unit: product.unit,
                            image_url: product.image_url || '',
                            stock_quantity: String(product.stock_quantity || 0),
                            minimum_stock: String(product.minimum_stock || 0),
                            is_available: product.is_available !== false,
                            featured: product.featured === true,
                            status: product.status || 'Active',
                            sku: product.sku || '',
                            serving_sizes: product.serving_sizes || [],
                            custom_category: '',
                          })
                        }}>
                          <Edit size={16} />
                        </button>
                        <button className="table-action-btn delete" onClick={() => void remove(product.id)}>
                          <Trash2 size={16} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

function OrdersSection() {
  const [orders, setOrders] = useState<any[]>([])
  const [status, setStatus] = useState('')
  const [loading, setLoading] = useState(false)

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return
    setLoading(true)
    try {
      const res = await fetch(apiUrl('orders'), { headers: { Authorization: `Bearer ${token}` } })
      const payload = await res.json()
      setOrders(Array.isArray(payload.orders) ? payload.orders : [])
    } catch {
      setOrders([])
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  const updateStatus = async (orderId: number, nextStatus: string) => {
    const token = localStorage.getItem('pazuri-admin-token')
    await fetch(apiUrl(`admin/orders/${orderId}/status`), {
      method: 'PUT',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: nextStatus }),
    })
    load()
  }

  const statusOptions = ['PENDING_CONFIRMATION', 'PROCESSING', 'READY', 'DISPATCHED', 'COMPLETED', 'CANCELLED']
  const visible = status ? orders.filter((order) => order.order_status === status) : orders

  return (
    <div className="section">
      <div className="page-header">
        <div className="page-header-content">
          <p className="section-kicker">Orders</p>
          <h1 className="page-title">Order Management</h1>
          <p className="page-subtitle">View, track, and manage customer orders</p>
        </div>
        <div className="page-header-actions">
          <select className="form-select form-input-md" value={status} onChange={(e) => setStatus(e.target.value)} style={{ minWidth: '200px' }}>
            <option value="">All Statuses</option>
            {statusOptions.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </div>
      </div>

      {loading ? (
        <div className="loading-state">Loading orders…</div>
      ) : visible.length === 0 ? (
        <div className="empty-state dashboard-card">
          <p className="text-tertiary">No orders match this view.</p>
        </div>
      ) : (
        <div className="dashboard-card">
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr className="table-header">
                  <th className="table-th">Reference</th>
                  <th className="table-th">Customer</th>
                  <th className="table-th">Contact</th>
                  <th className="table-th">Total</th>
                  <th className="table-th">Payment</th>
                  <th className="table-th">Status</th>
                  <th className="table-th">Action</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((order) => (
                  <tr key={order.id} className="table-row table-row-hover">
                    <td className="table-td"><code className="text-sm">{order.order_number}</code></td>
                    <td className="table-td"><span className="font-medium">{order.customer_name}</span></td>
                    <td className="table-td phone-number">{formatKenyanPhone(order.customer_phone)}</td>
                    <td className="table-td numeric"><strong>{formatKsh(Number(order.total || 0))}</strong></td>
                    <td className="table-td">
                      <span className={`badge ${order.payment_status === 'PAID' ? 'badge-success' : 'badge-warning'}`}>
                        {order.payment_status}
                      </span>
                    </td>
                    <td className="table-td">
                      <select
                        className="form-select form-input-sm"
                        value={order.order_status}
                        onChange={(e) => void updateStatus(order.id, e.target.value)}
                      >
                        {statusOptions.map((item) => <option key={item} value={item}>{item}</option>)}
                      </select>
                    </td>
                    <td className="table-td">
                      <button className="btn btn-ghost btn-sm" onClick={() => window.open(`/track/${encodeURIComponent(order.tracking_number)}`, '_blank')}>
                        <Eye size={16} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

function CategoriesSection() {
  const [categories, setCategories] = useState<HomepageCategory[]>([])
  const [editing, setEditing] = useState<HomepageCategory | null>(null)
  const [form, setForm] = useState({ name: '', image_url: '', display_order: '0', is_active: true, show_on_homepage: true })

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    const response = await fetch(apiUrl('admin/categories'), { headers: { Authorization: `Bearer ${token}` } })
    if (response.ok) setCategories((await response.json()).categories || [])
  }

  useEffect(() => { void load() }, [])

  const reset = () => {
    setEditing(null)
    setForm({ name: '', image_url: '', display_order: '0', is_active: true, show_on_homepage: true })
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const token = localStorage.getItem('pazuri-admin-token')
    const response = await fetch(apiUrl(editing ? `admin/categories/${editing.id}` : 'admin/categories'), {
      method: editing ? 'PUT' : 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...form, display_order: Number(form.display_order) }),
    })
    if (response.ok) { reset(); await load() }
  }

  const remove = async (categoryId: number) => {
    if (!window.confirm('Delete this category?')) return
    const token = localStorage.getItem('pazuri-admin-token')
    let response = await fetch(apiUrl(`admin/categories/${categoryId}`), { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } })
    if (response.status === 409) {
      const payload = await response.json().catch(() => ({}))
      const reassignment = window.prompt(`This category contains ${payload.product_count || 'some'} products. Enter a target category ID to reassign and delete:`)
      if (reassignment) {
        response = await fetch(apiUrl(`admin/categories/${categoryId}?reassign_to=${encodeURIComponent(reassignment)}`), { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } })
      }
    }
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}))
      window.alert(payload.error || 'Unable to delete category.')
    }
    await load()
  }

  return (
    <div className="section">
      <div className="page-header">
        <div className="page-header-content">
          <p className="section-kicker">Categories</p>
          <h1 className="page-title">Category Management</h1>
          <p className="page-subtitle">Manage product categories and their display settings</p>
        </div>
      </div>

      <div className="dashboard-card mb-6">
        <div style={{ padding: 'var(--space-5) var(--space-6)', borderBottom: '1px solid var(--color-border-light)' }}>
          <h3 className="text-lg font-medium">{editing ? 'Edit Category' : 'Add Category'}</h3>
        </div>
        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-2 gap-4" style={{ padding: 'var(--space-6)' }}>
          <div className="form-group">
            <label className="form-label">Name *</label>
            <input type="text" className="form-input form-input-md" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          </div>
          <div className="form-group">
            <label className="form-label">Display Order</label>
            <input type="number" className="form-input form-input-md" value={form.display_order} onChange={(e) => setForm({ ...form, display_order: e.target.value })} />
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Image URL</label>
            <div className="flex gap-2 flex-wrap">
              <input type="text" className="form-input form-input-md flex-1" value={form.image_url} onChange={(e) => setForm({ ...form, image_url: e.target.value })} />
              <label className="btn btn-secondary">
                <Upload size={18} />
                Upload Image
                <input type="file" accept="image/*" className="sr-only" onChange={(event) => {
                  const file = event.target.files?.[0]
                  if (file) void uploadAdminImage(file).then((url) => setForm((current) => ({ ...current, image_url: url }))).catch((error) => window.alert(error instanceof Error ? error.message : 'Upload failed'))
                }} />
              </label>
            </div>
            {form.image_url && <img src={form.image_url} alt="Preview" className="mt-2 h-32 w-auto object-cover rounded-lg" />}
          </div>
          <div className="form-group">
            <label className="form-label">Active</label>
            <select className="form-select form-input-md" value={form.is_active ? 'yes' : 'no'} onChange={(e) => setForm({ ...form, is_active: e.target.value === 'yes' })}>
              <option value="yes">Active</option>
              <option value="no">Inactive</option>
            </select>
          </div>
          <div className="form-group">
            <label className="form-label">Show on Homepage</label>
            <select className="form-select form-input-md" value={form.show_on_homepage ? 'yes' : 'no'} onChange={(e) => setForm({ ...form, show_on_homepage: e.target.value === 'yes' })}>
              <option value="yes">Visible</option>
              <option value="no">Hidden</option>
            </select>
          </div>
          <div className="form-group md:col-span-2 flex justify-end gap-3 pt-4 border-t">
            {editing && <button type="button" className="btn btn-secondary" onClick={reset}>Cancel</button>}
            <button type="submit" className="btn btn-primary">{editing ? 'Save Category' : 'Create Category'}</button>
          </div>
        </form>
      </div>

      <div className="dashboard-card">
        <div style={{ padding: 'var(--space-5) var(--space-6)', borderBottom: '1px solid var(--color-border-light)' }}>
          <h3 className="text-lg font-medium">Categories</h3>
        </div>
        {categories.length === 0 ? (
          <div className="empty-state" style={{ padding: 'var(--space-12) var(--space-6)' }}>
            <p className="text-tertiary">No categories found.</p>
          </div>
        ) : (
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr className="table-header">
                  <th className="table-th">Image</th>
                  <th className="table-th">Name</th>
                  <th className="table-th">Display Order</th>
                  <th className="table-th">Status</th>
                  <th className="table-th">Homepage</th>
                  <th className="table-th">Actions</th>
                </tr>
              </thead>
              <tbody>
                {categories.map((category) => (
                  <tr key={category.id} className="table-row table-row-hover">
                    <td className="table-td">
                      <img src={category.image_url || defaultHero.image_url} alt="" width="60" height="40" className="rounded-lg object-cover" />
                    </td>
                    <td className="table-td"><span className="font-medium">{category.name}</span></td>
                    <td className="table-td">{category.display_order}</td>
                    <td className="table-td">
                      <span className={`badge ${category.is_active ? 'badge-success' : 'badge-neutral'}`}>
                        {category.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </td>
                    <td className="table-td">
                      <span className={`badge ${category.show_on_homepage ? 'badge-primary' : 'badge-neutral'}`}>
                        {category.show_on_homepage ? 'Visible' : 'Hidden'}
                      </span>
                    </td>
                    <td className="table-td">
                      <div className="table-actions">
                        <button className="table-action-btn" onClick={() => {
                          setEditing(category)
                          setForm({
                            name: category.name,
                            image_url: category.image_url || '',
                            display_order: String(category.display_order),
                            is_active: category.is_active,
                            show_on_homepage: category.show_on_homepage,
                          })
                        }}>
                          <Edit size={16} />
                        </button>
                        <button className="table-action-btn delete" onClick={() => void remove(category.id)}>
                          <Trash2 size={16} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
function PosSection() {
  const [products, setProducts] = useState<Product[]>([])
  const [cart, setCart] = useState<Array<{ product: Product; quantity: number }>>([])
  const [selectedProductId, setSelectedProductId] = useState('')
  const [quantity, setQuantity] = useState('1')
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [sale, setSale] = useState<{
    receipt_number: string
    subtotal: number
    discount: number
    total: number
    payment_method: string
    created_at: string
    items: Array<{ product_name: string; quantity: number; unit_price: number; total_price: number }>
  } | null>(null)

  useEffect(() => {
    publicApi.products.list()
      .then(({ products: availableProducts }) => setProducts(availableProducts.filter((product) => product.is_available !== false && Number(product.stock_quantity) > 0)))
      .catch((loadError: unknown) => setError(loadError instanceof Error ? loadError.message : 'Unable to load products.'))
      .finally(() => setLoading(false))
  }, [])

  const addItem = () => {
    const product = products.find((candidate) => String(candidate.id) === selectedProductId)
    const units = Number(quantity)
    if (!product || !Number.isInteger(units) || units < 1) return
    const currentQuantity = cart.find((item) => item.product.id === product.id)?.quantity ?? 0
    if (currentQuantity + units > Number(product.stock_quantity)) {
      setError(`Only ${product.stock_quantity} units of ${product.name} are available.`)
      return
    }
    setError('')
    const existing = cart.find((item) => item.product.id === product.id)
    setCart(existing
      ? cart.map((item) => item.product.id === product.id ? { ...item, quantity: item.quantity + units } : item)
      : [...cart, { product, quantity: units }])
  }

  const completeSale = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!cart.length || submitting) return
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setError('Administrator session expired. Sign in again to complete a sale.')
      return
    }
    setSubmitting(true)
    setError('')
    try {
      const { sale: completedSale } = await publicApi.orders.createPosSale({
        items: cart.map(({ product, quantity: units }) => ({ product_id: product.id, quantity: units })),
        payment_method: 'Cash',
      }, token)
      setSale(completedSale)
      setCart([])
      setProducts((current) => current.map((product) => {
        const sold = completedSale.items.find((item) => item.product_name === product.name)
        return sold ? { ...product, stock_quantity: Number(product.stock_quantity) - sold.quantity } : product
      }).filter((product) => Number(product.stock_quantity) > 0))
    } catch (saleError) {
      setError(saleError instanceof Error ? saleError.message : 'Unable to complete sale.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="section">
      <div className="page-header">
        <div>
          <p className="section-kicker">POS</p>
          <h1 className="page-title">Point of Sale</h1>
        </div>
      </div>
      <div className="card">
        <form onSubmit={completeSale} className="grid gap-4">
          <div className="flex flex-wrap items-end gap-3">
            <label className="form-group" style={{ flex: '1 1 240px' }}>
              <span className="form-label">Product</span>
              <select className="form-select" value={selectedProductId} onChange={(event) => setSelectedProductId(event.target.value)} disabled={loading}>
                <option value="">{loading ? 'Loading products…' : 'Select a product'}</option>
                {products.map((product) => <option key={product.id} value={product.id}>{product.name} — {formatKsh(getProductPricing(product).price)}</option>)}
              </select>
            </label>
            <label className="form-group">
              <span className="form-label">Quantity</span>
              <input className="form-input" type="number" min="1" step="1" value={quantity} onChange={(event) => setQuantity(event.target.value)} />
            </label>
            <button type="button" className="btn btn-secondary" onClick={addItem} disabled={!selectedProductId}>Add item</button>
          </div>
          {cart.length > 0 && (
            <div className="overflow-x-auto">
              <table className="table">
                <thead><tr><th>Product</th><th>Quantity</th><th>Unit price</th><th>Line total</th><th /></tr></thead>
                <tbody>{cart.map(({ product, quantity: units }) => {
                  const unitPrice = getProductPricing(product).price
                  return <tr key={product.id}>
                    <td>{product.name}</td>
                    <td>{units}</td>
                    <td className="numeric">{formatKsh(unitPrice)}</td>
                    <td className="numeric">{formatKsh(unitPrice * units)}</td>
                    <td><button type="button" className="btn btn-ghost btn-sm" aria-label={`Remove ${product.name}`} onClick={() => setCart((current) => current.filter((item) => item.product.id !== product.id))}>Remove</button></td>
                  </tr>
                })}</tbody>
              </table>
            </div>
          )}
          {error && <p className="text-error" role="alert">{error}</p>}
          <div className="flex justify-between items-center">
            <strong>Subtotal <span className="numeric">{formatKsh(cart.reduce((total, item) => total + getProductPricing(item.product).price * item.quantity, 0))}</span></strong>
            <button className="btn btn-primary" type="submit" disabled={!cart.length || submitting}>{submitting ? 'Completing sale…' : 'Complete cash sale'}</button>
          </div>
        </form>
      </div>
      {sale && <PaymentSuccessAnimation
        status="success"
        orderNumber={sale.receipt_number}
        orderItems={sale.items.map((item) => ({ name: item.product_name, quantity: item.quantity, price: item.unit_price }))}
        orderTotal={sale.total}
        paymentStatus="COMPLETED"
        paymentMethod={sale.payment_method}
        createdAt={sale.created_at}
        successMessage="Sale completed successfully!"
        onContinueShopping={() => setSale(null)}
        showContinueShopping
        showViewOrder={false}
        autoCloseDelay={0}
      />}
    </div>
  )
}

function InventorySection() {
  return (
    <div className="section">
      <div className="page-header">
        <div>
          <p className="section-kicker">Inventory</p>
          <h1 className="page-title">Inventory Management</h1>
        </div>
      </div>
      <div className="card">
        <p className="text-tertiary">Inventory values are linked to the live product stock and movement records.</p>
      </div>
    </div>
  )
}
function OffersSection() {
  const [offers, setOffers] = useState<Offer[]>([])
  const [products, setProducts] = useState<Product[]>([])
  const [editing, setEditing] = useState<Offer | null>(null)
  const [form, setForm] = useState({
    title: '',
    description: '',
    image_url: '',
    badge: 'OFFER',
    product_id: '',
    promo_price: '',
    original_price: '',
    start_date: '',
    expiry_date: '',
    cta_label: 'Shop Offers',
    cta_url: '#offers',
    is_published: true,
  })

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return
    const headers = { Authorization: `Bearer ${token}` }
    const [offerRes, productRes] = await Promise.all([
      fetch(apiUrl('admin/offers'), { headers }),
      fetch(apiUrl('products'), { headers }),
    ])
    const offerPayload = offerRes.ok ? await offerRes.json() : { offers: [] }
    const productPayload = productRes.ok ? await productRes.json() : { products: [] }
    setOffers(Array.isArray(offerPayload.offers) ? offerPayload.offers : [])
    setProducts(Array.isArray(productPayload.products) ? productPayload.products : [])
  }

  useEffect(() => { void load() }, [])

  const reset = () => {
    setEditing(null)
    setForm({
      title: '',
      description: '',
      image_url: '',
      badge: 'OFFER',
      product_id: '',
      promo_price: '',
      original_price: '',
      start_date: '',
      expiry_date: '',
      cta_label: 'Shop Offers',
      cta_url: '#offers',
      is_published: true,
    })
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const token = localStorage.getItem('pazuri-admin-token')
    const payload = {
      ...form,
      product_id: form.product_id ? Number(form.product_id) : null,
      promo_price: Number(form.promo_price || 0),
      original_price: Number(form.original_price || 0),
    }
    const response = await fetch(apiUrl(editing ? `admin/offers/${editing.id}` : 'admin/offers'), {
      method: editing ? 'PUT' : 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (response.ok) { reset(); await load() }
  }

  const edit = (offer: Offer) => {
    setEditing(offer)
    setForm({
      title: offer.title,
      description: offer.description,
      image_url: offer.image_url || '',
      badge: offer.badge || 'OFFER',
      product_id: offer.product_id ? String(offer.product_id) : '',
      promo_price: offer.promo_price ? String(offer.promo_price) : '',
      original_price: offer.original_price ? String(offer.original_price) : '',
      start_date: offer.start_date ? offer.start_date.slice(0, 16) : '',
      expiry_date: offer.expiry_date ? offer.expiry_date.slice(0, 16) : '',
      cta_label: offer.cta_label || 'Shop Offers',
      cta_url: offer.cta_url || '#offers',
      is_published: offer.is_published !== false,
    })
  }

  const remove = async (offerId: number) => {
    const token = localStorage.getItem('pazuri-admin-token')
    await fetch(apiUrl(`admin/offers/${offerId}`), { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } })
    await load()
  }

  return (
    <div className="section">
      <div className="page-header">
        <div>
          <p className="section-kicker">Offers</p>
          <h1 className="page-title">Promotion Management</h1>
        </div>
      </div>

      <div className="card mb-6">
        <h3 className="text-lg font-medium mb-4">{editing ? 'Edit Promotion' : 'Create Promotion'}</h3>
        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="form-group">
            <label className="form-label">Title *</label>
            <input type="text" className="form-input form-input-md" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required />
          </div>
          <div className="form-group">
            <label className="form-label">Badge</label>
            <input type="text" className="form-input form-input-md" value={form.badge} onChange={(e) => setForm({ ...form, badge: e.target.value })} />
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Description</label>
            <textarea rows={3} className="form-textarea" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Background Image</label>
            <div className="flex gap-2 flex-wrap">
              <input type="text" className="form-input form-input-md flex-1" value={form.image_url} onChange={(e) => setForm({ ...form, image_url: e.target.value })} />
              <label className="btn btn-secondary">
                <Upload size={18} />
                Upload Image
                <input type="file" accept="image/*" className="sr-only" onChange={(event) => {
                  const file = event.target.files?.[0]
                  if (file) void uploadAdminImage(file).then((url) => setForm((current) => ({ ...current, image_url: url }))).catch((error) => window.alert(error instanceof Error ? error.message : 'Upload failed'))
                }} />
              </label>
            </div>
            {form.image_url && <img src={form.image_url} alt="Preview" className="mt-2 h-32 w-auto object-cover rounded-lg" />}
          </div>
          <div className="form-group">
            <label className="form-label">Linked Product</label>
            <select className="form-select form-input-md" value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })}>
              <option value="">No linked product</option>
              {products.map((product) => <option key={product.id} value={product.id}>{product.name}</option>)}
            </select>
          </div>
          <div className="form-group">
            <label className="form-label">Published</label>
            <select className="form-select form-input-md" value={form.is_published ? 'yes' : 'no'} onChange={(e) => setForm({ ...form, is_published: e.target.value === 'yes' })}>
              <option value="yes">Published</option>
              <option value="no">Deactivated</option>
            </select>
          </div>
          <div className="form-group">
            <label className="form-label">Start Date</label>
            <input type="datetime-local" className="form-input form-input-md" value={form.start_date} onChange={(e) => setForm({ ...form, start_date: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">End Date</label>
            <input type="datetime-local" className="form-input form-input-md" value={form.expiry_date} onChange={(e) => setForm({ ...form, expiry_date: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">CTA Label</label>
            <input type="text" className="form-input form-input-md" value={form.cta_label} onChange={(e) => setForm({ ...form, cta_label: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">CTA Destination</label>
            <input type="text" className="form-input form-input-md" value={form.cta_url} onChange={(e) => setForm({ ...form, cta_url: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Promotion Price</label>
            <input type="number" className="form-input form-input-md" value={form.promo_price} onChange={(e) => setForm({ ...form, promo_price: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Original Price</label>
            <input type="number" className="form-input form-input-md" value={form.original_price} onChange={(e) => setForm({ ...form, original_price: e.target.value })} />
          </div>
          <div className="form-group md:col-span-2 flex justify-end gap-3 pt-4 border-t">
            {editing && <button type="button" className="btn btn-secondary" onClick={reset}>Cancel</button>}
            <button type="submit" className="btn btn-primary">{editing ? 'Save Promotion' : 'Create Promotion'}</button>
          </div>
        </form>
      </div>

      <div className="card">
        <h3 className="text-lg font-medium mb-4">Campaigns</h3>
        {offers.length === 0 ? (
          <div className="empty-state">
            <p className="text-tertiary">No promotions have been created.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr className="table-header">
                  <th className="table-th">Image</th>
                  <th className="table-th">Title</th>
                  <th className="table-th">Badge</th>
                  <th className="table-th">Linked Product</th>
                  <th className="table-th">Promo Price</th>
                  <th className="table-th">Original Price</th>
                  <th className="table-th">Status</th>
                  <th className="table-th">Validity</th>
                  <th className="table-th">Actions</th>
                </tr>
              </thead>
              <tbody>
                {offers.map((offer) => (
                  <tr key={offer.id} className="table-row table-row-hover">
                    <td className="table-td">
                      <img src={offer.image_url || defaultHero.image_url} alt="" width="60" height="40" className="rounded-lg object-cover" />
                    </td>
                    <td className="table-td"><span className="font-medium">{offer.title}</span></td>
                    <td className="table-td"><span className="badge badge-accent">{offer.badge}</span></td>
                    <td className="table-td">
                      {products.find((p) => p.id === offer.product_id)?.name || '—'}
                    </td>
                    <td className="table-td"><strong>{formatKsh(Number(offer.promo_price || 0))}</strong></td>
                    <td className="table-td"><del>{formatKsh(Number(offer.original_price || 0))}</del></td>
                    <td className="table-td">
                      <span className={`badge ${offer.is_published ? 'badge-success' : 'badge-neutral'}`}>
                        {offer.is_published ? 'Published' : 'Deactivated'}
                      </span>
                    </td>
                    <td className="table-td text-sm">
                      {offer.start_date ? new Date(offer.start_date).toLocaleDateString() : 'Always'} –{' '}
                      {offer.expiry_date ? new Date(offer.expiry_date).toLocaleDateString() : 'No expiry'}
                    </td>
                    <td className="table-td">
                      <div className="flex gap-2">
                        <button className="btn btn-ghost btn-sm" onClick={() => edit(offer)}>
                          <Edit size={16} />
                        </button>
                        <button className="btn btn-ghost btn-sm btn-error" onClick={() => void remove(offer.id)}>
                          <Trash2 size={16} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

function DealsSection() {
  const [deals, setDeals] = useState<any[]>([])
  const [products, setProducts] = useState<Product[]>([])
  const [editing, setEditing] = useState<number | null>(null)
  const [form, setForm] = useState({
    title: '',
    description: '',
    image_url: '',
    deal_type: 'bundle',
    original_price: '',
    deal_price: '',
    discount_info: '',
    product_ids: [] as number[],
    start_date: '',
    end_date: '',
    is_active: true,
    is_featured: false,
    display_order: '0',
  })

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    const headers = { Authorization: `Bearer ${token}` }
    const [dealRes, productRes] = await Promise.all([
      fetch(apiUrl('admin/deals'), { headers }),
      fetch(apiUrl('admin/products'), { headers }),
    ])
    if (dealRes.ok) setDeals((await dealRes.json()).deals || [])
    if (productRes.ok) setProducts((await productRes.json()).products || [])
  }

  useEffect(() => { void load() }, [])

  const reset = () => {
    setEditing(null)
    setForm({
      title: '',
      description: '',
      image_url: '',
      deal_type: 'bundle',
      original_price: '',
      deal_price: '',
      discount_info: '',
      product_ids: [],
      start_date: '',
      end_date: '',
      is_active: true,
      is_featured: false,
      display_order: '0',
    })
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const token = localStorage.getItem('pazuri-admin-token')
    const payload = {
      ...form,
      original_price: Number(form.original_price || 0),
      deal_price: Number(form.deal_price || 0),
      display_order: Number(form.display_order || 0),
      product_ids: form.product_ids,
    }
    const response = await fetch(apiUrl(editing ? `admin/deals/${editing}` : 'admin/deals'), {
      method: editing ? 'PUT' : 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (response.ok) {
      reset()
      await load()
    }
  }

  const remove = async (dealId: number) => {
    if (!window.confirm('Delete this deal?')) return
    const token = localStorage.getItem('pazuri-admin-token')
    await fetch(apiUrl(`admin/deals/${dealId}`), { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } })
    await load()
  }

  const editDeal = (deal: any) => {
    setEditing(deal.id)
    setForm({
      title: deal.title,
      description: deal.description || '',
      image_url: deal.image_url || '',
      deal_type: deal.deal_type || 'bundle',
      original_price: String(deal.original_price || ''),
      deal_price: String(deal.deal_price || ''),
      discount_info: deal.discount_info || '',
      product_ids: deal.product_ids || [],
      start_date: deal.start_date ? deal.start_date.slice(0, 16) : '',
      end_date: deal.end_date ? deal.end_date.slice(0, 16) : '',
      is_active: deal.is_active !== false,
      is_featured: deal.is_featured === true,
      display_order: String(deal.display_order || 0),
    })
  }

  return (
    <div className="section">
      <div className="page-header">
        <div>
          <p className="section-kicker">Deals</p>
          <h1 className="page-title">Deal Management</h1>
        </div>
      </div>

      <div className="card mb-6">
        <h3 className="text-lg font-medium mb-4">{editing ? 'Edit Deal' : 'Create Deal'}</h3>
        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="form-group">
            <label className="form-label">Title *</label>
            <input type="text" className="form-input form-input-md" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required />
          </div>
          <div className="form-group">
            <label className="form-label">Deal Type</label>
            <select className="form-select form-input-md" value={form.deal_type} onChange={(e) => setForm({ ...form, deal_type: e.target.value })}>
              <option value="bundle">Bundle</option>
              <option value="discount">Discount</option>
              <option value="fixed-price">Fixed Price</option>
            </select>
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Description</label>
            <textarea rows={3} className="form-textarea" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Original Price</label>
            <input type="number" min="0" className="form-input form-input-md" value={form.original_price} onChange={(e) => setForm({ ...form, original_price: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Deal Price</label>
            <input type="number" min="0" className="form-input form-input-md" value={form.deal_price} onChange={(e) => setForm({ ...form, deal_price: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Discount / Label</label>
            <input type="text" className="form-input form-input-md" value={form.discount_info} onChange={(e) => setForm({ ...form, discount_info: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Display Order</label>
            <input type="number" className="form-input form-input-md" value={form.display_order} onChange={(e) => setForm({ ...form, display_order: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Start Date</label>
            <input type="datetime-local" className="form-input form-input-md" value={form.start_date} onChange={(e) => setForm({ ...form, start_date: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">End Date</label>
            <input type="datetime-local" className="form-input form-input-md" value={form.end_date} onChange={(e) => setForm({ ...form, end_date: e.target.value })} />
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Image</label>
            <div className="flex gap-2 flex-wrap">
              <input type="text" className="form-input form-input-md flex-1" value={form.image_url} onChange={(e) => setForm({ ...form, image_url: e.target.value })} />
              <label className="btn btn-secondary">
                <Upload size={18} />
                Upload Image
                <input type="file" accept="image/*" className="sr-only" onChange={(event) => {
                  const file = event.target.files?.[0]
                  if (file) void uploadAdminImage(file).then((url) => setForm((current) => ({ ...current, image_url: url }))).catch((error) => window.alert(error instanceof Error ? error.message : 'Upload failed'))
                }} />
              </label>
            </div>
            {form.image_url && <img src={form.image_url} alt="Preview" className="mt-2 h-32 w-auto object-cover rounded-lg" />}
          </div>
          <div className="form-group">
            <label className="form-label">Status</label>
            <select className="form-select form-input-md" value={form.is_active ? 'active' : 'inactive'} onChange={(e) => setForm({ ...form, is_active: e.target.value === 'active' })}>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Included Products</label>
            <select multiple className="form-select form-input-md" value={form.product_ids.map(String)} onChange={(event) => setForm({ ...form, product_ids: Array.from(event.currentTarget.selectedOptions).map((option) => Number(option.value)) })}>
              {products.map((product) => <option key={product.id} value={product.id}>{product.name}</option>)}
            </select>
          </div>
          <div className="form-group md:col-span-2 flex justify-end gap-3 pt-4 border-t">
            {editing && <button type="button" className="btn btn-secondary" onClick={reset}>Cancel</button>}
            <button type="submit" className="btn btn-primary">{editing ? 'Save Deal' : 'Create Deal'}</button>
          </div>
        </form>
      </div>

      <div className="card">
        <h3 className="text-lg font-medium mb-4">Deals</h3>
        {deals.length === 0 ? (
          <div className="empty-state">
            <p className="text-tertiary">No deals have been created.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr className="table-header">
                  <th className="table-th">Image</th>
                  <th className="table-th">Title</th>
                  <th className="table-th">Type</th>
                  <th className="table-th">Original Price</th>
                  <th className="table-th">Deal Price</th>
                  <th className="table-th">Discount</th>
                  <th className="table-th">Status</th>
                  <th className="table-th">Actions</th>
                </tr>
              </thead>
              <tbody>
                {deals.map((deal) => (
                  <tr key={deal.id} className="table-row table-row-hover">
                    <td className="table-td">
                      <img src={deal.image_url || defaultHero.image_url} alt="" width="60" height="40" className="rounded-lg object-cover" />
                    </td>
                    <td className="table-td"><span className="font-medium">{deal.title}</span></td>
                    <td className="table-td"><span className="badge badge-primary">{deal.deal_type}</span></td>
                    <td className="table-td"><del>{formatKsh(Number(deal.original_price || 0))}</del></td>
                    <td className="table-td"><strong className="text-accent">{formatKsh(Number(deal.deal_price || 0))}</strong></td>
                    <td className="table-td">{deal.discount_info || `${Math.round((1 - Number(deal.deal_price || 0) / Number(deal.original_price || 1)) * 100)}%`}</td>
                    <td className="table-td">
                      <span className={`badge ${deal.is_active ? 'badge-success' : 'badge-neutral'}`}>
                        {deal.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </td>
                    <td className="table-td">
                      <div className="flex gap-2">
                        <button className="btn btn-ghost btn-sm" onClick={() => editDeal(deal)}>
                          <Edit size={16} />
                        </button>
                        <button className="btn btn-ghost btn-sm btn-error" onClick={() => void remove(deal.id)}>
                          <Trash2 size={16} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
function HeroSlidesSection() {
  const [slides, setSlides] = useState<Array<HeroContent & { id: number; sort_order?: number; is_published?: boolean }>>([])
  const [editing, setEditing] = useState<number | null>(null)
  const [form, setForm] = useState({
    title: 'Sourced from Lake Victoria.',
    subtitle: 'Sourced from Lake Victoria.',
    description: '',
    image_url: '',
    cta_label: '',
    cta_url: '',
    sort_order: '0',
    is_published: true,
  })

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    const response = await fetch(apiUrl('admin/content/hero'), { headers: { Authorization: `Bearer ${token}` } })
    if (response.ok) {
      const payload = await response.json()
      setSlides(Array.isArray(payload.slides) ? payload.slides : [])
    }
  }

  useEffect(() => { void load() }, [])

  const reset = () => {
    setEditing(null)
    setForm({
      title: 'Sourced from Lake Victoria.',
      subtitle: 'Sourced from Lake Victoria.',
      description: '',
      image_url: '',
      cta_label: '',
      cta_url: '',
      sort_order: '0',
      is_published: true,
    })
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const token = localStorage.getItem('pazuri-admin-token')
    const payload = { ...form, sort_order: Number(form.sort_order || 0) }
    const response = await fetch(apiUrl(editing ? 'admin/content/hero' : 'admin/content/hero'), {
      method: editing ? 'PUT' : 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(editing ? { ...payload, id: editing } : payload),
    })
    if (response.ok) { reset(); await load() }
  }

  const remove = async (slideId: number) => {
    const token = localStorage.getItem('pazuri-admin-token')
    await fetch(apiUrl(`admin/content/hero?id=${slideId}`), { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } })
    await load()
  }

  return (
    <div className="section">
      <div className="page-header">
        <div>
          <p className="section-kicker">Hero Section</p>
          <h1 className="page-title">Promotional Slides</h1>
        </div>
      </div>

      <div className="card mb-6">
        <h3 className="text-lg font-medium mb-4">{editing ? 'Edit Promotional Slide' : 'Create Promotional Slide'}</h3>
        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="form-group md:col-span-2">
            <label className="form-label">Slide Image *</label>
            <div className="flex gap-2 flex-wrap">
              <input type="text" className="form-input form-input-md flex-1" value={form.image_url} onChange={(e) => setForm({ ...form, image_url: e.target.value })} required />
              <label className="btn btn-secondary">
                <Upload size={18} />
                Upload Image
                <input type="file" accept="image/*" className="sr-only" onChange={(event) => {
                  const file = event.target.files?.[0]
                  if (file) void uploadAdminImage(file).then((url) => setForm((current) => ({ ...current, image_url: url }))).catch((error) => window.alert(error instanceof Error ? error.message : 'Upload failed'))
                }} />
              </label>
            </div>
            {form.image_url && <img src={form.image_url} alt="Preview" className="mt-2 h-32 w-auto object-cover rounded-lg" />}
          </div>
          <div className="form-group">
            <label className="form-label">Title</label>
            <input type="text" className="form-input form-input-md" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Subtitle</label>
            <input type="text" className="form-input form-input-md" value={form.subtitle} onChange={(e) => setForm({ ...form, subtitle: e.target.value })} />
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Description</label>
            <textarea rows={3} className="form-textarea" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">CTA Label</label>
            <input type="text" className="form-input form-input-md" value={form.cta_label} onChange={(e) => setForm({ ...form, cta_label: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">CTA URL</label>
            <input type="text" className="form-input form-input-md" value={form.cta_url} onChange={(e) => setForm({ ...form, cta_url: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Display Order</label>
            <input type="number" className="form-input form-input-md" value={form.sort_order} onChange={(e) => setForm({ ...form, sort_order: e.target.value })} />
          </div>
          <div className="form-group">
            <label className="form-label">Status</label>
            <select className="form-select form-input-md" value={form.is_published ? 'active' : 'inactive'} onChange={(e) => setForm({ ...form, is_published: e.target.value === 'active' })}>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>
          </div>
          <div className="form-group md:col-span-2 flex justify-end gap-3 pt-4 border-t">
            {editing && <button type="button" className="btn btn-secondary" onClick={reset}>Cancel</button>}
            <button type="submit" className="btn btn-primary">{editing ? 'Save Slide' : 'Create Slide'}</button>
          </div>
        </form>
      </div>

      <div className="card">
        <h3 className="text-lg font-medium mb-4">Promotional Slides</h3>
        {slides.length === 0 ? (
          <div className="empty-state">
            <p className="text-tertiary">No promotional slides have been created.</p>
          </div>
        ) : (
          <div className="grid grid-2 md:grid-3 lg:grid-4 gap-4">
            {slides.map((slide) => (
              <div key={slide.id} className="card card-interactive">
                <img src={slide.image_url || defaultHero.image_url} alt="" className="w-full h-40 object-cover rounded-lg mb-3" />
                <h4 className="font-medium mb-1">{slide.title || 'Promotional Slide'}</h4>
                <p className="text-tertiary text-sm mb-3">
                  {slide.is_published ? 'Active' : 'Inactive'} · Order {slide.sort_order ?? 0}
                </p>
                <div className="flex gap-2">
                  <button className="btn btn-ghost btn-sm flex-1" onClick={() => {
                    setEditing(slide.id)
                    setForm({
                      title: slide.title || '',
                      subtitle: slide.subtitle || '',
                      description: slide.description || '',
                      image_url: slide.image_url || '',
                      cta_label: slide.cta_label || '',
                      cta_url: slide.cta_url || '',
                      sort_order: String(slide.sort_order ?? 0),
                      is_published: slide.is_published !== false,
                    })
                  }}>
                    <Edit size={16} /> Edit
                  </button>
                  <button className="btn btn-ghost btn-sm btn-error" onClick={() => void remove(slide.id)}>
                    <Trash2 size={16} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

function AdminDashboardPage() {
  const navigate = useNavigate()
  const [section, setSection] = useState('Overview')
  const [authenticated, setAuthenticated] = useState(false)
  const [authLoading, setAuthLoading] = useState(true)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => localStorage.getItem('pazuri-admin-sidebar-collapsed') === 'true')

  const toggleAdminNavigation = () => {
    if (window.innerWidth <= 760) {
      setDrawerOpen((open) => !open)
      return
    }
    setSidebarCollapsed((collapsed) => {
      const next = !collapsed
      localStorage.setItem('pazuri-admin-sidebar-collapsed', String(next))
      return next
    })
  }

  useEffect(() => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setAuthenticated(false)
      setAuthLoading(false)
      return
    }

    const verify = async () => {
      try {
        const response = await fetch(apiUrl('auth/me'), {
          headers: { Authorization: `Bearer ${token}` },
        })
        setAuthenticated(response.ok)
        if (!response.ok) localStorage.removeItem('pazuri-admin-token')
      } catch {
        setAuthenticated(false)
        localStorage.removeItem('pazuri-admin-token')
      } finally {
        setAuthLoading(false)
      }
    }

    verify()
  }, [])

  const handleLogout = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (token) {
      await fetch(apiUrl('auth/logout'), {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      }).catch(() => undefined)
    }
    localStorage.removeItem('pazuri-admin-token')
    navigate('/admin')
  }

  if (authLoading) return <div className="admin-auth-loading" role="status">Verifying administrator access…</div>
  if (!authenticated) return <Navigate to="/admin" replace />

  const adminSections = [
    { id: 'Overview', icon: LayoutDashboard, label: 'Overview' },
    { id: 'Hero Slides', icon: Image, label: 'Hero Section' },
    { id: 'Products', icon: Package, label: 'Products' },
    { id: 'POS', icon: CreditCard, label: 'Point of Sale' },
    { id: 'Orders', icon: ShoppingBag, label: 'Orders' },
    { id: 'Offers', icon: Tag, label: 'Offers & Deals' },
    { id: 'Categories', icon: Package, label: 'Categories' },
    { id: 'Loyalty', icon: Gift, label: 'Loyalty Customers' },
    { id: 'Analytics', icon: BarChart2, label: 'Analytics' },
    { id: 'Settings', icon: Settings, label: 'Settings' },
  ]

  return (
    <div className={`admin-shell-layout${sidebarCollapsed ? ' sidebar-collapsed' : ''}`}>
      <aside className={`admin-sidebar${drawerOpen ? ' drawer-open' : ''}`} id="admin-navigation">
        <div className="brand-block admin-brand-block"><PazuriBrand iconSize={52} /></div>
        <nav className="sidebar-nav" aria-label="Admin sections">
          {adminSections.map((item) => (
            <button
              key={item.id}
              type="button"
              className={section === item.id ? 'sidebar-link active' : 'sidebar-link'}
              aria-label={item.label}
              title={sidebarCollapsed ? item.label : undefined}
              onClick={() => { setSection(item.id); setDrawerOpen(false) }}
            >
              <item.icon size={20} />
              <span>{item.label}</span>
            </button>
          ))}
          <button key="Logout" type="button" className="sidebar-link logout-link" aria-label="Logout" title={sidebarCollapsed ? 'Logout' : undefined} onClick={handleLogout}>
            <LogOutIcon size={20} />
            <span>Logout</span>
          </button>
        </nav>
      </aside>
      {drawerOpen && <button type="button" className="admin-drawer-overlay open" aria-label="Close admin navigation" onClick={() => setDrawerOpen(false)} />}

      <main className="admin-main-panel">
        <header className="admin-topbar">
          <button
            type="button"
            className="admin-menu-button"
            aria-label={window.innerWidth <= 760 ? (drawerOpen ? 'Close admin navigation' : 'Open admin navigation') : (sidebarCollapsed ? 'Expand admin sidebar' : 'Collapse admin sidebar')}
            aria-expanded={window.innerWidth <= 760 ? drawerOpen : !sidebarCollapsed}
            aria-controls="admin-navigation"
            onClick={toggleAdminNavigation}
          >
            <Menu size={20} />
          </button>
          <div className="admin-topbar-left">
            <p className="admin-topbar-kicker">Dashboard</p>
            <h1 className="admin-topbar-title">{section}</h1>
          </div>
          <div className="admin-topbar-actions">
            <button type="button" className="btn btn-ghost admin-topbar-btn" onClick={() => navigate('/')}>
              <Home size={18} />
              Storefront
            </button>
          </div>
        </header>

        <div className="admin-content-panel">
          {section === 'Overview' && <OverviewSection />}
          {section === 'Hero Slides' && <HeroSlidesSection />}
          {section === 'Products' && <ProductsSection />}
          {section === 'Inventory' && <ProductsSection />}
          {section === 'Orders' && <OrdersSection />}
          {section === 'Orders & Tracking' && <OrdersSection />}
          {section === 'POS' && <PosSection />}
          {section === 'Offers' && <OffersSection />}
          {section === 'Deals' && <DealsSection />}
          {section === 'Categories' && <CategoriesSection />}
          {section === 'Loyalty' && <LoyaltyEnrollmentSection />}
          {section === 'WhatsApp' && <WhatsAppSection />}
          {section === 'Reports' && <ReportsSection />}
          {section === 'Analytics' && <AnalyticsSection />}
          {section === 'Settings' && <SettingsSection />}
          {section === 'Profile' && <AdminProfileSection />}
        {section === 'Profile' && <AdminProfileSection />}
        </div>
      </main>
    </div>
  )
}

function LoyaltyEnrollmentSection() {
  const [customers, setCustomers] = useState<LoyaltyAccount[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selectedCustomerId, setSelectedCustomerId] = useState<number | null>(null)
  const [customerDetails, setCustomerDetails] = useState<{
    account: LoyaltyAccount
    transactions: LoyaltyTransaction[]
    orders: Array<{ id: number; order_number: string; total: number; order_status: string; created_at: string }>
    redemptions: Array<{ id: number; points_reserved: number; monetary_value: number; status: string; created_at: string }>
  } | null>(null)
  const [detailsLoading, setDetailsLoading] = useState(false)

  const loadCustomers = useCallback(async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) throw new Error('Administrator session is missing.')
    const response = await loyaltyApi.customers({ page: 1, per_page: 100, search: '' }, token)
    setCustomers(response.customers)
  }, [])

  useEffect(() => {
    loadCustomers()
      .catch((loadError) => setError(loadError instanceof Error ? loadError.message : 'Unable to load loyalty accounts.'))
      .finally(() => setLoading(false))
  }, [loadCustomers])

  const viewCustomerDetails = async (customer: LoyaltyAccount) => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setError('Administrator session is missing.')
      return
    }
    setSelectedCustomerId(customer.id)
    setCustomerDetails(null)
    setError('')
    setDetailsLoading(true)
    try {
      setCustomerDetails(await loyaltyApi.customerDetail(token, customer.id))
    } catch (detailsError) {
      setError(detailsError instanceof Error ? detailsError.message : 'Unable to load customer details.')
    } finally {
      setDetailsLoading(false)
    }
  }

  return (
    <section className="section">
      <div className="section-header">
        <div>
          <h2>Loyalty customers</h2>
          <p>Review enrolled customers, loyalty transactions, and order-linked redemptions.</p>
        </div>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      {loading ? <p role="status">Loading loyalty accounts…</p> : (
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead>
              <tr><th>Customer</th><th>Phone</th><th>Points</th><th>Action</th></tr>
            </thead>
            <tbody>
              {customers.map((customer) => (
                <tr key={customer.id}>
                  <td>{customer.customer_name || 'Customer'}</td>
                  <td className="phone-number">{formatKenyanPhone(customer.phone)}</td>
                  <td>{customer.available_points.toLocaleString()}</td>
                  <td>
                    <Button type="button" variant="secondary" size="sm" loading={detailsLoading && selectedCustomerId === customer.id} onClick={() => void viewCustomerDetails(customer)}>
                      View details
                    </Button>
                  </td>
                </tr>
              ))}
              {customers.length === 0 && <tr><td colSpan={4}>No loyalty accounts found.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
      {selectedCustomerId !== null && (
        <div className="dashboard-card mt-6" aria-live="polite">
          <div className="dashboard-section-header">
            <h3>{customerDetails?.account.customer_name || 'Customer details'}</h3>
            <Button type="button" variant="ghost" size="sm" onClick={() => { setSelectedCustomerId(null); setCustomerDetails(null) }}>Close</Button>
          </div>
          {detailsLoading ? <p role="status">Loading customer details…</p> : customerDetails && (
            <div className="grid gap-6">
              <p>{formatKenyanPhone(customerDetails.account.phone)} · {customerDetails.account.available_points.toLocaleString()} available points</p>
              <div>
                <h4>Recent transactions</h4>
                {customerDetails.transactions.length ? customerDetails.transactions.slice(0, 10).map((transaction) => (
                  <p key={transaction.id}>{transaction.points > 0 ? '+' : ''}{transaction.points.toLocaleString()} points · {transaction.description} · {new Date(transaction.created_at).toLocaleDateString()}</p>
                )) : <p>No loyalty transactions recorded.</p>}
              </div>
              <div>
                <h4>Recent redemptions</h4>
                {customerDetails.redemptions.length ? customerDetails.redemptions.map((redemption) => (
                  <p key={redemption.id}>{redemption.points_reserved.toLocaleString()} points · {formatKsh(redemption.monetary_value)} · {redemption.status} · {new Date(redemption.created_at).toLocaleDateString()}</p>
                )) : <p>No redemptions recorded.</p>}
              </div>
              <div>
                <h4>Recent orders</h4>
                {customerDetails.orders.length ? customerDetails.orders.map((order) => (
                  <p key={order.id}>{order.order_number} · {formatKsh(order.total)} · {order.order_status} · {new Date(order.created_at).toLocaleDateString()}</p>
                )) : <p>No recent orders found.</p>}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

// ============================================================
// CUSTOMER LOYALTY DASHBOARD
// ============================================================

function LoyaltyDashboardPage() {
  const navigate = useNavigate()
  const [step, setStep] = useState<'welcome' | 'register' | 'setup' | 'dashboard' | 'terms'>('welcome')
  const [phone, setPhone] = useState('')
  const [pin, setPin] = useState('')
  const [pinConfirmation, setPinConfirmation] = useState('')
  const [currentPin, setCurrentPin] = useState('')
  const [showPinChange, setShowPinChange] = useState(false)
  const [pinChangeError, setPinChangeError] = useState('')
  const [pinChangeNotice, setPinChangeNotice] = useState('')
  const [enrollmentCode, setEnrollmentCode] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(false)
  const [token, setToken] = useState<string | null>(null)
  const [account, setAccount] = useState<LoyaltyAccount | null>(null)
  const [settings, setSettings] = useState<LoyaltySettings | null>(null)
  const [transactions, setTransactions] = useState<LoyaltyTransaction[]>([])
  const [transactionsPage, setTransactionsPage] = useState(1)
  const [transactionsLoading, setTransactionsLoading] = useState(false)
  const [hasConsented, setHasConsented] = useState(false)
  const [terms, setTerms] = useState<LoyaltyTerms | null>(null)
  const [showTerms, setShowTerms] = useState(false)
  const [showLogoutConfirm, setShowLogoutConfirm] = useState(false)

  // Format phone for display (mask middle digits)
  const formatPhoneDisplay = (phoneNumber: string) => {
    const cleaned = phoneNumber.replace(/\D/g, '')
    if (cleaned.startsWith('254') && cleaned.length === 12) {
      return `+254 ${cleaned.slice(3, 6)} ${cleaned.slice(6, 9)} ${cleaned.slice(9)}`
    }
    if (cleaned.startsWith('0') && cleaned.length === 10) {
      return `0${cleaned.slice(1, 4)} ${cleaned.slice(4, 7)} ${cleaned.slice(7)}`
    }
    return phoneNumber
  }

  const loginWithPin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (pin.length !== 4 || !/^\d{4}$/.test(pin)) {
      setError('Enter your 4-digit PIN.')
      return
    }
    setLoading(true)
    setError('')
    setNotice('')
    try {
      const response = await fetch(apiUrl('loyalty/login'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ phone, pin }),
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Phone number or PIN is incorrect.')
      sessionStorage.setItem('pazuri-loyalty-token', payload.token)
      setToken(payload.token)
      setAccount(payload.account)
      setSettings(payload.settings)
      setHasConsented(Boolean(payload.has_consented))
      setPin('')
      await loadTransactions(payload.token, 1)
      setStep('dashboard')
    } catch (loginError) {
      setError(loginError instanceof Error ? loginError.message : 'Phone number or PIN is incorrect.')
    } finally {
      setLoading(false)
    }
  }

  const registerLoyaltyAccount = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!/^\d{4}$/.test(pin)) {
      setError('Choose a 4-digit PIN.')
      return
    }
    if (pin !== pinConfirmation) {
      setError('PIN confirmation does not match.')
      return
    }

    setLoading(true)
    setError('')
    try {
      const response = await fetch(apiUrl('loyalty/register'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ phone, pin, pin_confirmation: pinConfirmation }),
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Unable to create your loyalty account.')
      sessionStorage.setItem('pazuri-loyalty-token', payload.token)
      setToken(payload.token)
      setAccount(payload.account)
      setSettings(payload.settings)
      setHasConsented(Boolean(payload.has_consented))
      setPhone(payload.account.phone)
      setPin('')
      setPinConfirmation('')
      setNotice('')
      await loadTransactions(payload.token, 1)
      setStep('dashboard')
    } catch (registrationError) {
      setError(registrationError instanceof Error ? registrationError.message : 'Unable to create your loyalty account.')
    } finally {
      setLoading(false)
    }
  }

  const setupPin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!/^\d{4}$/.test(pin)) {
      setError('Choose a 4-digit PIN.')
      return
    }
    if (pin !== pinConfirmation) {
      setError('PIN confirmation does not match.')
      return
    }
    setLoading(true)
    setError('')
    try {
      const response = await fetch(apiUrl('loyalty/setup-pin'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          phone,
          enrollment_code: enrollmentCode.trim(),
          pin,
          pin_confirmation: pinConfirmation,
        }),
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Unable to set your PIN.')
      setPin('')
      setPinConfirmation('')
      setEnrollmentCode('')
      setNotice('PIN set. Sign in with your phone number and PIN.')
      setStep('welcome')
    } catch (setupError) {
      setError(setupError instanceof Error ? setupError.message : 'Unable to set your PIN.')
    } finally {
      setLoading(false)
    }
  }

  const changePin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!token) return
    if (!/^\d{4}$/.test(currentPin) || !/^\d{4}$/.test(pin)) {
      setPinChangeError('Enter your current and new 4-digit PINs.')
      return
    }
    if (pin !== pinConfirmation) {
      setPinChangeError('PIN confirmation does not match.')
      return
    }

    setLoading(true)
    setPinChangeError('')
    setPinChangeNotice('')
    try {
      const response = await fetch(apiUrl('loyalty/change-pin'), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          current_pin: currentPin,
          new_pin: pin,
          pin_confirmation: pinConfirmation,
        }),
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Unable to change your PIN.')
      setCurrentPin('')
      setPin('')
      setPinConfirmation('')
      setPinChangeNotice('PIN changed successfully.')
      setShowPinChange(false)
    } catch (changeError) {
      setPinChangeError(changeError instanceof Error ? changeError.message : 'Unable to change your PIN.')
    } finally {
      setLoading(false)
    }
  }

  const loadTransactions = useCallback(async (authToken: string | null, page = 1, append = false) => {
    if (!authToken) return
    setTransactionsLoading(true)
    try {
      const response = await fetch(apiUrl(`loyalty/transactions?page=${page}&per_page=20`), {
        headers: { Authorization: `Bearer ${authToken}` },
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Failed to load transactions')
      setTransactions((current) => append ? [...current, ...payload.transactions] : payload.transactions)
    } catch (err) {
      console.error('Failed to load transactions:', err)
      setError(err instanceof Error ? err.message : 'Failed to load transaction history.')
    } finally {
      setTransactionsLoading(false)
    }
  }, [])

  useEffect(() => {
    const savedToken = sessionStorage.getItem('pazuri-loyalty-token')
    if (!savedToken) return
    let active = true
    const restoreSession = async () => {
      try {
        const response = await fetch(apiUrl('loyalty/account'), {
          headers: { Authorization: `Bearer ${savedToken}` },
        })
        const payload = await response.json().catch(() => ({}))
        if (!response.ok) throw new Error(payload.error || 'Session expired.')
        if (!active) return
        setToken(savedToken)
        setAccount(payload.account)
        setSettings(payload.settings)
        setHasConsented(Boolean(payload.has_consented))
        setStep('dashboard')
        await loadTransactions(savedToken, 1)
      } catch {
        sessionStorage.removeItem('pazuri-loyalty-token')
      }
    }
    void restoreSession()
    return () => { active = false }
  }, [loadTransactions])

  const handleLogout = () => {
    setShowLogoutConfirm(true)
  }

  const confirmLogout = async () => {
    if (token) {
      try {
        await fetch(apiUrl('loyalty/logout'), {
          method: 'POST',
          headers: { Authorization: `Bearer ${token}` },
        })
      } catch (logoutError) {
        console.error('Unable to revoke loyalty session.', logoutError)
      }
    }
    sessionStorage.removeItem('pazuri-loyalty-token')
    setToken(null)
    setAccount(null)
    setSettings(null)
    setTransactions([])
    setPhone('')
    setPin('')
    setPinConfirmation('')
    setCurrentPin('')
    setShowPinChange(false)
    setPinChangeError('')
    setPinChangeNotice('')
    setEnrollmentCode('')
    setStep('welcome')
    setHasConsented(false)
    setShowLogoutConfirm(false)
  }

  const fetchTermsContent = async () => {
    try {
      const response = await fetch(apiUrl('loyalty/terms'))
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Failed to load terms')
      setTerms(payload.terms)
      setShowTerms(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load terms')
    }
  }

  const acceptTerms = async () => {
    if (!token) return
    setLoading(true)
    try {
      const response = await fetch(apiUrl('loyalty/terms/accept'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ terms_version: terms?.version || '1.0' }),
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Failed to accept terms')
      setHasConsented(true)
      setAccount(payload.account)
      setShowTerms(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to accept terms')
    } finally {
      setLoading(false)
    }
  }

  const declineTerms = async () => {
    if (!token) return
    setLoading(true)
    try {
      const response = await fetch(apiUrl('loyalty/terms/decline'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ terms_version: terms?.version || '1.0' }),
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Failed to decline terms')
      setHasConsented(false)
      setAccount(payload.account)
      setShowTerms(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to decline terms')
    } finally {
      setLoading(false)
    }
  }

  // Calculate progress to next reward
  const getNextRewardThreshold = () => {
    if (!settings || !account) return { threshold: 2000, progress: 0 }
    const minRedemption = parseInt(settings.min_redemption_points || '50')
    const currentPoints = account.available_points
    // Find the next threshold based on typical reward tiers
    const tiers = [50, 100, 200, 500, 1000, 2000, 5000, 10000]
    const nextThreshold = tiers.find(t => t > currentPoints) || tiers[tiers.length - 1]
    const progress = Math.min(100, (currentPoints / nextThreshold) * 100)
    return { threshold: nextThreshold, progress }
  }

  const { threshold, progress } = getNextRewardThreshold()
  const pointsNeeded = Math.max(0, threshold - (account?.available_points || 0))

  // Render functions for different steps
  const renderPhoneField = () => (
    <div className="form-group">
      <label htmlFor="loyalty-phone" className="form-label">Registered phone number</label>
      <div className="phone-input-wrapper">
        <span className="phone-prefix">+254</span>
        <input
          id="loyalty-phone"
          type="tel"
          autoComplete="tel"
          className="form-input form-input-lg"
          value={phone}
          onChange={(event) => {
            let value = event.target.value.replace(/\D/g, '')
            if (value.startsWith('254')) value = value.slice(3)
            if (value.startsWith('0')) value = value.slice(1)
            setPhone(value.slice(0, 9))
          }}
          placeholder="7XX XXX XXX"
          maxLength={9}
          required
          inputMode="numeric"
        />
      </div>
    </div>
  )

  const renderWelcome = () => (
    <div className="loyalty-welcome">
      <div className="loyalty-welcome-card">
        <div className="loyalty-welcome-brand">
          <PazuriBrand iconSize={56} />
        </div>
        <h1>Welcome to Pazuri Fish Rewards</h1>
        <p className="loyalty-welcome-tagline">Earn points on every order. Redeem for discounts and exclusive rewards.</p>

        <form onSubmit={loginWithPin} className="loyalty-phone-form">
          {renderPhoneField()}
          <label htmlFor="loyalty-pin" className="form-label">4-digit PIN</label>
          <input
            id="loyalty-pin"
            type="password"
            inputMode="numeric"
            autoComplete="current-password"
            pattern="[0-9]{4}"
            maxLength={4}
            className="form-input form-input-lg"
            value={pin}
            onChange={(event) => setPin(event.target.value.replace(/\D/g, '').slice(0, 4))}
            required
          />
          {error && <p className="form-error" role="alert">{error}</p>}
          {notice && <p className="text-success" role="status">{notice}</p>}
          <Button type="submit" fullWidth size="lg" loading={loading}>
            {loading ? 'Signing in…' : 'Sign in'}
          </Button>
        </form>

        <p className="loyalty-welcome-note">
          First time or forgotten your PIN? Ask staff to verify your identity and issue a one-time setup code.
          <button type="button" onClick={() => { setError(''); setNotice(''); setPin(''); setPinConfirmation(''); setStep('register') }} className="link-button">Create account</button>
          <button type="button" onClick={() => { setError(''); setNotice(''); setPin(''); setPinConfirmation(''); setStep('setup') }} className="link-button">Forgot PIN? Reset with staff</button>
          <button type="button" onClick={fetchTermsContent} className="link-button">View Terms & Conditions</button>
        </p>
      </div>
    </div>
  )

  const renderPinSetup = () => (
    <div className="loyalty-verify">
      <div className="loyalty-verify-card">
        <div className="loyalty-verify-brand">
          <PazuriBrand iconSize={48} />
        </div>
        <h1>Reset your PIN</h1>
        <p className="loyalty-verify-phone">Ask staff to verify your identity and provide a single-use reset code.</p>

        <form onSubmit={setupPin} className="loyalty-otp-form">
          {renderPhoneField()}
          <label htmlFor="loyalty-enrollment-code" className="form-label">One-time setup code</label>
          <input
            id="loyalty-enrollment-code"
            type="text"
            autoComplete="one-time-code"
            className="form-input form-input-lg"
            value={enrollmentCode}
            onChange={(event) => setEnrollmentCode(event.target.value)}
            required
          />
          <label htmlFor="loyalty-new-pin" className="form-label">Choose a 4-digit PIN</label>
          <input
            id="loyalty-new-pin"
            type="password"
            inputMode="numeric"
            autoComplete="new-password"
            pattern="[0-9]{4}"
            maxLength={4}
            className="form-input form-input-lg"
            value={pin}
            onChange={(event) => setPin(event.target.value.replace(/\D/g, '').slice(0, 4))}
            required
          />
          <label htmlFor="loyalty-confirm-pin" className="form-label">Confirm your 4-digit PIN</label>
          <input
            id="loyalty-confirm-pin"
            type="password"
            inputMode="numeric"
            autoComplete="new-password"
            pattern="[0-9]{4}"
            maxLength={4}
            className="form-input form-input-lg"
            value={pinConfirmation}
            onChange={(event) => setPinConfirmation(event.target.value.replace(/\D/g, '').slice(0, 4))}
            required
          />
          {error && <p className="form-error" role="alert">{error}</p>}
          <Button type="submit" fullWidth size="lg" loading={loading}>
            {loading ? 'Saving PIN…' : 'Save PIN'}
          </Button>
        </form>

        <div className="loyalty-verify-actions">
          <button type="button" onClick={() => { setStep('welcome'); setError(''); }} className="link-button">
            Back to sign in
          </button>
        </div>
      </div>
    </div>
  )

  const renderRegistration = () => (
    <div className="loyalty-verify">
      <div className="loyalty-verify-card">
        <div className="loyalty-verify-brand">
          <PazuriBrand iconSize={48} />
        </div>
        <h1>Create your loyalty account</h1>
        <p className="loyalty-verify-phone">Use your Kenyan mobile number and create a 4-digit PIN.</p>
        <form onSubmit={registerLoyaltyAccount} className="loyalty-phone-form">
          {renderPhoneField()}
          <label htmlFor="loyalty-create-pin" className="form-label">Create a 4-digit PIN</label>
          <input
            id="loyalty-create-pin"
            type="password"
            inputMode="numeric"
            autoComplete="new-password"
            pattern="[0-9]{4}"
            maxLength={4}
            className="form-input form-input-lg"
            value={pin}
            onChange={(event) => setPin(event.target.value.replace(/\D/g, '').slice(0, 4))}
            required
          />
          <label htmlFor="loyalty-register-confirm-pin" className="form-label">Confirm your PIN</label>
          <input
            id="loyalty-register-confirm-pin"
            type="password"
            inputMode="numeric"
            autoComplete="new-password"
            pattern="[0-9]{4}"
            maxLength={4}
            className="form-input form-input-lg"
            value={pinConfirmation}
            onChange={(event) => setPinConfirmation(event.target.value.replace(/\D/g, '').slice(0, 4))}
            required
          />
          {error && <p className="form-error" role="alert">{error}</p>}
          <Button type="submit" fullWidth size="lg" loading={loading}>
            {loading ? 'Creating account…' : 'Create Account'}
          </Button>
        </form>
        <div className="loyalty-verify-actions">
          <button type="button" onClick={() => { setStep('welcome'); setError(''); }} className="link-button">
            Back to sign in
          </button>
        </div>
      </div>
    </div>
  )

  const renderDashboard = () => {
    if (!account || !settings) return null

    const pointsPerKes = parseFloat(settings.points_per_kes || '1')
    const pointValue = parseFloat(settings.point_value_kes || '1')
    const maxRedemptionPercent = parseFloat(settings.max_redemption_percent || '30')

    return (
      <div className="loyalty-dashboard">
        {/* Header */}
        <header className="loyalty-dashboard-header">
          <div className="loyalty-header-left">
            <button type="button" onClick={handleLogout} className="loyalty-logout-btn" aria-label="Log out">
              <LogOut size={20} />
            </button>
            <div>
              <h1>My Rewards</h1>
              <p className="loyalty-phone-display">Logged in as {formatPhoneDisplay(account.phone)}</p>
            </div>
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setShowPinChange((visible) => !visible)
                setCurrentPin('')
                setPin('')
                setPinConfirmation('')
                setPinChangeError('')
                setPinChangeNotice('')
              }}
            >
              Change PIN
            </Button>
          </div>
        </header>

        {showPinChange && (
          <section className="loyalty-verify" aria-labelledby="change-pin-heading">
            <div className="loyalty-verify-card">
              <h2 id="change-pin-heading">Change your PIN</h2>
              <p>Confirm your current PIN before choosing a new one.</p>
              <form onSubmit={changePin} className="loyalty-phone-form">
                <label htmlFor="loyalty-current-pin" className="form-label">Current 4-digit PIN</label>
                <input
                  id="loyalty-current-pin"
                  type="password"
                  inputMode="numeric"
                  autoComplete="current-password"
                  pattern="[0-9]{4}"
                  maxLength={4}
                  className="form-input form-input-lg"
                  value={currentPin}
                  onChange={(event) => setCurrentPin(event.target.value.replace(/\D/g, '').slice(0, 4))}
                  required
                />
                <label htmlFor="loyalty-change-new-pin" className="form-label">New 4-digit PIN</label>
                <input
                  id="loyalty-change-new-pin"
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  pattern="[0-9]{4}"
                  maxLength={4}
                  className="form-input form-input-lg"
                  value={pin}
                  onChange={(event) => setPin(event.target.value.replace(/\D/g, '').slice(0, 4))}
                  required
                />
                <label htmlFor="loyalty-change-confirm-pin" className="form-label">Confirm new PIN</label>
                <input
                  id="loyalty-change-confirm-pin"
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  pattern="[0-9]{4}"
                  maxLength={4}
                  className="form-input form-input-lg"
                  value={pinConfirmation}
                  onChange={(event) => setPinConfirmation(event.target.value.replace(/\D/g, '').slice(0, 4))}
                  required
                />
                {pinChangeError && <p className="form-error" role="alert">{pinChangeError}</p>}
                <div className="loyalty-verify-actions">
                  <Button type="submit" loading={loading}>Save new PIN</Button>
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => {
                      setShowPinChange(false)
                      setCurrentPin('')
                      setPin('')
                      setPinConfirmation('')
                      setPinChangeError('')
                    }}
                  >
                    Cancel
                  </Button>
                </div>
              </form>
            </div>
          </section>
        )}
        {pinChangeNotice && <p className="text-success" role="status">{pinChangeNotice}</p>}

        {/* Balance Card */}
        <section className="loyalty-balance-section" aria-labelledby="balance-heading">
          <div className="loyalty-balance-card">
            <div className="loyalty-balance-content">
              <h2 id="balance-heading">Your Loyalty Balance</h2>
              <div className="loyalty-points-display">
                <span className="loyalty-points-value">{account.available_points.toLocaleString()}</span>
                <span className="loyalty-points-label">Points</span>
              </div>
              <div className="loyalty-points-breakdown">
                <span>Earned: <strong>{account.total_earned.toLocaleString()}</strong></span>
                <span>Redeemed: <strong>{account.total_redeemed.toLocaleString()}</strong></span>
              </div>
            </div>
            <div className="loyalty-balance-visual">
              <div className="loyalty-points-ring" style={{ '--progress': `${Math.min(100, (account.available_points / threshold) * 100)}%` } as React.CSSProperties}>
                <span className="ring-value">{account.available_points.toLocaleString()}</span>
              </div>
            </div>
          </div>
        </section>

        {/* Progress to Next Reward */}
        <section className="loyalty-progress-section" aria-labelledby="progress-heading">
          <div className="loyalty-progress-card">
            <h3 id="progress-heading">Progress to Next Reward</h3>
            <div className="loyalty-progress-bar-container">
              <div className="loyalty-progress-bar" role="progressbar" aria-valuenow={Math.round(progress)} aria-valuemin={0} aria-valuemax={100}>
                <div className="loyalty-progress-fill" style={{ width: `${progress}%` }} />
              </div>
            </div>
            <div className="loyalty-progress-labels">
              <span>{account.available_points.toLocaleString()} / {threshold.toLocaleString()} points</span>
              <span>{pointsNeeded > 0 ? `Earn ${pointsNeeded.toLocaleString()} more points` : 'Reward unlocked!'}</span>
            </div>
            <p className="loyalty-progress-note">
              1 point = KSh {pointValue} · Max {maxRedemptionPercent}% of order value · Min {settings.min_redemption_points} points
            </p>
          </div>
        </section>

        {/* Available Rewards */}
        <section className="loyalty-rewards-section" aria-labelledby="rewards-heading">
          <h3 id="rewards-heading">Available Rewards</h3>
          <p role="status">
            Reward redemption is temporarily unavailable because checkout does not apply loyalty points yet. Your points have not been used.
          </p>
          <div className="loyalty-rewards-grid">
            <RewardCard
              name="Free Delivery"
              description="Get free delivery on your next order"
              pointsCost={100}
              icon={<Truck size={24} />}
              available={account.available_points >= 100}
            />
            <RewardCard
              name="KSh 50 Off"
              description="Get KSh 50 discount on your next order"
              pointsCost={50}
              icon={<Award size={24} />}
              available={account.available_points >= 50}
            />
            <RewardCard
              name="KSh 100 Off"
              description="Get KSh 100 discount on your next order"
              pointsCost={100}
              icon={<Award size={24} />}
              available={account.available_points >= 100}
            />
            <RewardCard
              name="KSh 200 Off"
              description="Get KSh 200 discount on your next order"
              pointsCost={200}
              icon={<Award size={24} />}
              available={account.available_points >= 200}
            />
            <RewardCard
              name="KSh 500 Off"
              description="Get KSh 500 discount on your next order"
              pointsCost={500}
              icon={<Trophy size={24} />}
              available={account.available_points >= 500}
            />
            <RewardCard
              name="KSh 1000 Off"
              description="Get KSh 1000 discount on your next order"
              pointsCost={1000}
              icon={<Star size={24} />}
              available={account.available_points >= 1000}
            />
          </div>
        </section>

        {/* Transaction History */}
        <section className="loyalty-history-section" aria-labelledby="history-heading">
          <div className="loyalty-history-header">
            <h3 id="history-heading">Transaction History</h3>
            <button type="button" onClick={() => {
              const nextPage = transactionsPage + 1
              setTransactionsPage(nextPage)
              void loadTransactions(token, nextPage, true)
            }} className="link-button" disabled={transactionsLoading}>
              Load More
            </button>
          </div>
          <div className="loyalty-transactions">
            {transactions.length === 0 ? (
              <div className="loyalty-empty-history">
                <HelpCircle size={32} className="loyalty-empty-icon" />
                <p>No transactions yet</p>
                <span>Start shopping to earn points!</span>
              </div>
            ) : (
              transactions.map((tx) => (
                <LoyaltyTransactionItem key={tx.id} transaction={tx} />
              ))
            )}
          </div>
          {transactionsLoading && <div className="loyalty-loading">Loading more transactions…</div>}
        </section>
      </div>
    )
  }

  // Main render based on step
  if (step === 'welcome') return renderWelcome()
  if (step === 'register') return renderRegistration()
  if (step === 'setup') return renderPinSetup()
  return renderDashboard()
}

// Reward Card Component
function RewardCard({ name, description, pointsCost, icon, available }: {
  name: string
  description: string
  pointsCost: number
  icon: React.ReactNode
  available: boolean
}) {
  return (
    <article className="loyalty-reward-card unavailable">
      <div className="loyalty-reward-icon">{icon}</div>
      <h4>{name}</h4>
      <p>{description}</p>
      <div className="loyalty-reward-cost">
        <span>{pointsCost.toLocaleString()} points</span>
      </div>
      <Button
        variant="secondary"
        fullWidth
        disabled
      >
        {available ? 'Unavailable' : 'Not enough points'}
      </Button>
    </article>
  )
}

// Transaction Item Component
function LoyaltyTransactionItem({ transaction }: { transaction: LoyaltyTransaction }) {
  const isEarn = transaction.points > 0
  const typeLabels: Record<string, string> = {
    earn: 'Order Purchase',
    redeem: 'Reward Redeemed',
    bonus: 'Bonus Points',
    adjustment: 'Adjustment',
    refund: 'Refund',
    expire: 'Points Expired',
  }

  return (
    <article className="loyalty-transaction-item">
      <div className="loyalty-tx-icon">
        {isEarn ? <ArrowUpRight size={16} /> : <Award size={16} />}
      </div>
      <div className="loyalty-tx-details">
        <div className="loyalty-tx-main">
          <strong>{typeLabels[transaction.transaction_type] || transaction.transaction_type}</strong>
          <span className="loyalty-tx-points">{isEarn ? '+' : ''}{transaction.points.toLocaleString()} pts</span>
        </div>
        <div className="loyalty-tx-meta">
          <span>{transaction.description || ''}</span>
          <time>{new Date(transaction.created_at).toLocaleDateString()}</time>
        </div>
      </div>
      <div className="loyalty-tx-balance">Balance: {transaction.balance_after.toLocaleString()}</div>
    </article>
  )
}

// Terms Modal
function LoyaltyTermsModal({ terms, onAccept, onDecline, onClose, loading }: {
  terms: LoyaltyTerms | null
  onAccept: () => void
  onDecline: () => void
  onClose: () => void
  loading: boolean
}) {
  if (!terms) return null

  return (
    <div className="loyalty-terms-modal-backdrop" onClick={onClose}>
      <div className="loyalty-terms-modal" onClick={e => e.stopPropagation()} role="dialog" aria-modal="true" aria-labelledby="terms-title">
        <header className="loyalty-terms-header">
          <h2 id="terms-title">{terms.title}</h2>
          <button type="button" onClick={onClose} className="terms-close-btn" aria-label="Close terms">
            <X size={24} />
          </button>
        </header>
        <div className="loyalty-terms-content">
          <p>{terms.intro}</p>
          {terms.sections.map((section, i) => (
            <section key={i} className="terms-section">
              <h3>{section.title}</h3>
              <p>{section.content}</p>
            </section>
          ))}
        </div>
        <footer className="loyalty-terms-footer">
          <Button variant="secondary" onClick={onDecline} disabled={loading}>
            {terms.decline_button}
          </Button>
          <Button variant="primary" onClick={onAccept} disabled={loading} loading={loading}>
            {terms.accept_button}
          </Button>
        </footer>
      </div>
    </div>
  )
}

// Logout Confirmation Modal
function LogoutConfirmModal({ onConfirm, onClose }: { onConfirm: () => void; onClose: () => void }) {
  return (
    <div className="loyalty-modal-backdrop" onClick={onClose}>
      <div className="loyalty-modal" onClick={e => e.stopPropagation()} role="dialog" aria-modal="true">
        <h3>Log out of your loyalty account?</h3>
        <p>You'll need to verify your phone number again to access your rewards.</p>
        <div className="loyalty-modal-actions">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button variant="primary" onClick={onConfirm}>Log Out</Button>
        </div>
      </div>
    </div>
  )
}

function OrderTrackingPage() {
  const { trackingNumber: routeTrackingNumber } = useParams()
  const [trackingNumber, setTrackingNumber] = useState(routeTrackingNumber ? decodeURIComponent(routeTrackingNumber) : '')
  const [order, setOrder] = useState<any | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [polling, setPolling] = useState(false)

  // Three customer-facing stages
  const CUSTOMER_STAGES = [
    { id: 'placed', label: 'Order Placed', description: 'Your order has been successfully received.', icon: PackageCheck },
    { id: 'process', label: 'Order In Process', description: 'Your order is being prepared.', icon: RotateCcw },
    { id: 'delivered', label: 'Order Delivered', description: 'Your order has been delivered. Enjoy!', icon: CheckCircle },
  ] as const

  // Map backend statuses to customer-facing stages
  const getStageFromStatus = (status: string): 0 | 1 | 2 => {
    const placedStatuses = ['PENDING_CONFIRMATION', 'PENDING', 'CONFIRMED']
    const processStatuses = ['PROCESSING', 'PREPARING', 'READY', 'ACCEPTED', 'DISPATCHED', 'OUT_FOR_DELIVERY']
    const deliveredStatuses = ['COMPLETED', 'DELIVERED']

    if (deliveredStatuses.includes(status)) return 2
    if (processStatuses.includes(status)) return 1
    return 0
  }

  const getStageTimestamp = (stageIndex: 0 | 1 | 2, orderData: any): string | null => {
    if (!orderData?.status_history) return null
    const statuses = [
      ['PENDING_CONFIRMATION', 'PENDING', 'CONFIRMED'],
      ['PROCESSING', 'PREPARING', 'READY', 'ACCEPTED', 'DISPATCHED', 'OUT_FOR_DELIVERY'],
      ['COMPLETED', 'DELIVERED'],
    ][stageIndex]

    const update = orderData.status_history.find((item: any) => statuses.includes(item.status))
    return update?.created_at || null
  }

  const trackOrder = async (event?: FormEvent<HTMLFormElement>) => {
    event?.preventDefault()
    const normalized = trackingNumber.trim()
    if (!normalized) return
    setLoading(true)
    setError('')
    setOrder(null)
    try {
      const response = await fetch(apiUrl(`orders/tracking/${encodeURIComponent(normalized)}`))
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Unable to find that tracking number.')
      setOrder(payload.order)
      // Start polling for updates if order is not completed
      if (payload.order && getStageFromStatus(payload.order.status) < 2) {
        startPolling(normalized)
      }
    } catch (trackingError) {
      setError(trackingError instanceof Error ? trackingError.message : 'Unable to track this order.')
    } finally {
      setLoading(false)
    }
  }

  const startPolling = (normalizedTracking: string) => {
    setPolling(true)
    const pollInterval = setInterval(async () => {
      try {
        const response = await fetch(apiUrl(`orders/tracking/${encodeURIComponent(normalizedTracking)}`))
        if (response.ok) {
          const payload = await response.json().catch(() => ({}))
          if (payload.order) {
            setOrder(payload.order)
            if (getStageFromStatus(payload.order.status) >= 2) {
              clearInterval(pollInterval)
              setPolling(false)
            }
          }
        }
      } catch {
        // Silently fail polling
      }
    }, 30000) // Poll every 30 seconds

    // Store interval ID for cleanup
    ;(window as any).__trackingPollInterval = pollInterval
  }

  const stopPolling = () => {
    if ((window as any).__trackingPollInterval) {
      clearInterval((window as any).__trackingPollInterval)
      ;(window as any).__trackingPollInterval = null
    }
    setPolling(false)
  }

  useEffect(() => {
    if (routeTrackingNumber) void trackOrder()
    return () => stopPolling()
  }, [routeTrackingNumber])

  const activeStage = order ? getStageFromStatus(order.status) : -1

  // Check for reduced motion preference
  const prefersReducedMotion = typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches

  return (
    <main className="tracking-page">
      <header className="tracking-brand"><PazuriBrand iconSize={62} /></header>
      <section className="tracking-search-card">
        <p className="section-kicker">Pazuri Fish delivery</p>
        <h1>Track Your Order</h1>
        <p>Enter your order tracking number below to see the latest status of your delivery.</p>
        <form onSubmit={trackOrder}>
          <input
            value={trackingNumber}
            onChange={(event) => setTrackingNumber(event.target.value)}
            placeholder="PAZ-2026-000123"
            aria-label="Tracking number"
          />
          <button type="submit" className="primary-button" disabled={loading || !trackingNumber.trim()}>
            {loading ? 'Tracking…' : 'Track Order'}
          </button>
        </form>
        {error ? <p className="checkout-error" role="alert">{error}</p> : null}
      </section>

      {order ? (
        <section className="tracking-result" aria-labelledby="track-heading">
          <header className="tracking-result-header">
            <h2 id="track-heading" className="tracking-result-heading">Track Your Order</h2>
            {polling && <span className="tracking-live-badge" aria-live="polite">Live updates enabled</span>}
          </header>
          {/* Order Summary */}
          <div className="tracking-summary">
            <div><span>Tracking number</span><strong>{order.tracking_number}</strong></div>
            <div><span>Order date</span><strong>{order.order_date ? new Date(order.order_date).toLocaleString() : 'Not available'}</strong></div>
            <div><span>Current status</span><strong>{CUSTOMER_STAGES[activeStage]?.label || 'Order Placed'}</strong></div>
            <div><span>Total</span><strong>{formatKsh(Number(order.total || 0))}</strong></div>
          </div>

          {/* Three-Stage Timeline */}
          <ol className="tracking-timeline-three-stage" role="list" aria-label="Order progress">
            {CUSTOMER_STAGES.map((stage, index) => {
              const isComplete = index < activeStage
              const isActive = index === activeStage
              const isPending = index > activeStage
              const timestamp = getStageTimestamp(index as 0 | 1 | 2, order)
              const Icon = stage.icon

              return (
                <li
                  key={stage.id}
                  className={`timeline-stage ${isComplete ? 'complete' : ''} ${isActive ? 'active' : ''} ${isPending ? 'pending' : ''}`}
                  style={{
                    '--stage-index': index,
                    transitionDelay: prefersReducedMotion ? '0ms' : `${index * 150}ms`
                  } as React.CSSProperties}
                >
                  {/* Connecting line (except for last stage) */}
                  {index < CUSTOMER_STAGES.length - 1 && (
                    <div className="timeline-connector">
                      <div className="timeline-connector-fill" style={{
                        width: isComplete ? '100%' : isActive ? '50%' : '0%',
                        transition: prefersReducedMotion ? 'none' : 'width 0.6s cubic-bezier(0.4, 0, 0.2, 1)'
                      }} />
                    </div>
                  )}

                  <div className="timeline-stage-content">
                    {/* Stage Indicator */}
                    <div className="timeline-indicator" aria-hidden="true">
                      {isComplete ? (
                        <CircleCheck size={20} className="indicator-complete" />
                      ) : isActive ? (
                        <>
                          <CircleDot size={28} className="indicator-active" />
                          <div className="indicator-pulse-ring" />
                        </>
                      ) : (
                        <span className="indicator-pending">{index + 1}</span>
                      )}
                    </div>

                    {/* Stage Info */}
                    <div className="timeline-info">
                      <div className="timeline-header">
                        <Icon size={18} className="timeline-icon" aria-hidden="true" />
                        <strong className="timeline-label">{stage.label}</strong>
                      </div>
                      <p className="timeline-description">{stage.description}</p>
                      {timestamp && (
                        <time className="timeline-timestamp" dateTime={timestamp}>
                          {new Date(timestamp).toLocaleString()}
                        </time>
                      )}
                      {isActive && !timestamp && (
                        <span className="timeline-pending-text">Currently in progress…</span>
                      )}
                      {isPending && (
                        <span className="timeline-pending-text">Pending</span>
                      )}
                    </div>
                  </div>
                </li>
              )
            })}
          </ol>

          {/* Order Items */}
          <div className="tracking-items">
            <h2>Products Ordered</h2>
            {order.items.map((item: any) => (
              <div key={item.product_id || item.product_name} className="tracking-item">
                <StorefrontImage
                  source={item.image_url || item.image}
                  alt=""
                  sizes="56px"
                  loading="lazy"
                  className="tracking-item-image"
                />
                <div className="tracking-item-details">
                  <span className="tracking-item-name">{item.product_name}</span>
                  <span className="tracking-item-qty">× {item.quantity}</span>
                </div>
                <strong className="tracking-item-price">{formatKsh(Number(item.total_price || 0))}</strong>
              </div>
            ))}
          </div>

          {/* Delivery Info */}
          {(order.delivery_address || order.delivery_area) && (
            <div className="tracking-delivery">
              <h3>Delivery Details</h3>
              <div className="tracking-delivery-grid">
                {order.delivery_area && (
                  <div><span>Area</span><strong>{order.delivery_area}</strong></div>
                )}
                {order.delivery_address && (
                  <div><span>Address</span><strong>{order.delivery_address}</strong></div>
                )}
                {order.payment_status && (
                  <div><span>Payment</span><strong className={`payment-status-${order.payment_status.toLowerCase()}`}>{order.payment_status}</strong></div>
                )}
              </div>
            </div>
          )}

          {/* Status History (collapsible) */}
          {order.status_history && order.status_history.length > 0 && (
            <details className="tracking-history">
              <summary>View Status History</summary>
              <ul className="tracking-history-list">
                {order.status_history
                  .slice()
                  .reverse()
                  .map((update: any, idx: number) => (
                    <li key={update.id || idx} className="tracking-history-item">
                      <span className="tracking-history-status">{update.status}</span>
                      <span className="tracking-history-note">{update.note}</span>
                      <time className="tracking-history-time" dateTime={update.created_at}>
                        {new Date(update.created_at).toLocaleString()}
                      </time>
                    </li>
                  ))}
              </ul>
            </details>
          )}

        </section>
      ) : null}
    </main>
  )
}

function ProductDetailPage() {
  const { productId } = useParams()
  const navigate = useNavigate()
  const [product, setProduct] = useState<Product | null>(null)
  const [error, setError] = useState('')
  const [actionError, setActionError] = useState('')
  const [detailQuantity, setDetailQuantity] = useState(1)

  useEffect(() => {
    const load = async () => {
      if (!productId) {
        setError('Product not found.')
        return
      }

      try {
        const response = await fetch(apiUrl(`products/${productId}`))
        if (!response.ok) {
          setError('Product not found.')
          return
        }

        const payload = await response.json().catch(() => ({}))
        const serverProduct = payload.product || payload

        if (serverProduct && typeof serverProduct === 'object' && 'id' in serverProduct) {
          setProduct(serverProduct as Product)
          return
        }

        setProduct(null)
      } catch {
        setProduct(null)
      }
    }

    void load()
  }, [productId])

  if (error) return <div className="product-detail-page"><p className="product-detail-empty">{error}</p><button className="primary-button" type="button" onClick={() => navigate('/')}>Back to store</button></div>
  if (!product) return <div className="product-detail-page"><p className="product-detail-empty">Loading product…</p></div>

  const addProductToBasket = () => {
    setActionError('')
    if (product.is_available === false || Number(product.stock_quantity ?? 0) <= 0) {
      setActionError(`${product.name} is currently unavailable.`)
      return false
    }
    const cart = readCartItems()
    const existing = cart.find((entry) => entry.id === product.id)
    if (existing) {
      const available = Number(product.stock_quantity ?? 0)
      if (available > 0 && existing.quantity + detailQuantity > available) {
        setActionError(`Only ${available} units of ${product.name} are available.`)
        return false
      }
      cart.splice(cart.indexOf(existing), 1, { ...existing, quantity: existing.quantity + detailQuantity })
    } else {
      cart.push({ ...product, quantity: detailQuantity, price: getProductPricing(product).price, image: localImage(product.image_url || product.image) })
    }
    writeCartItems(cart)
    return true
  }

  const buyProductNow = () => {
    if (addProductToBasket()) navigate('/#checkout')
  }

  return (
    <div className="product-detail-page">
      <header className="detail-topbar">
        <div className="brand-block"><PazuriBrand iconSize={52} /></div>
        <Button variant="secondary" onClick={() => navigate('/')}>Back to store</Button>
      </header>
      <main className="product-detail-layout">
        <div className="product-detail-image-wrap">
          <img
            src={localImage(product.image_url || product.image)}
            alt={product.name}
            onError={(event) => { event.currentTarget.onerror = null; event.currentTarget.src = defaultHero.image_url }}
          />
        </div>
        <div className="product-detail-copy">
          <span className="section-kicker">{product.category}</span>
          <h1>{product.name}</h1>
          <div className="price-row detail-price-row">
            <strong className="numeric">{formatKsh(getProductPricing(product).price)}</strong>
            <span>{product.unit}</span>
          </div>
          <p className="product-detail-description">{product.description}</p>
          <div className="detail-specs">
            <h3>Specifications</h3>
            <p>{product.specifications || 'Freshly sourced daily for quality and consistency.'}</p>
          </div>
          <div className="detail-meta">
            <span>Availability: {product.is_available ? 'Available' : 'Unavailable'}</span>
            <span>Stock: {product.stock_quantity ?? 0}</span>
          </div>
          <div className="detail-quantity" aria-label="Product quantity">
            <Button variant="ghost" size="sm" onClick={() => setDetailQuantity((quantity) => Math.max(1, quantity - 1))} aria-label="Decrease quantity">−</Button>
            <span className="detail-quantity-value">{detailQuantity}</span>
            <Button variant="ghost" size="sm" onClick={() => setDetailQuantity((quantity) => Math.min(Number(product.stock_quantity ?? 99), quantity + 1))} aria-label="Increase quantity">+</Button>
          </div>
          <div className="detail-actions">
            <Button
              variant="primary"
              size="lg"
              onClick={addProductToBasket}
              disabled={product.is_available === false || Number(product.stock_quantity ?? 0) <= 0}
            >
              Add to Cart
            </Button>
            <Button
              variant="accent"
              size="lg"
              onClick={buyProductNow}
              disabled={product.is_available === false || Number(product.stock_quantity ?? 0) <= 0}
            >
              Buy Now
            </Button>
          </div>
          {actionError ? <p className="product-action-error" role="alert">{actionError}</p> : null}
        </div>
      </main>
    </div>
  )
}

function AdminRegisterPage() {
  const navigate = useNavigate()
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState(false)
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    setSuccess(false)

    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters.')
      return
    }

    setLoading(true)

    try {
      const response = await fetch(apiUrl('auth/register'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ full_name: fullName, email, password }),
      })

      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.error || 'Unable to create account.')

      setSuccess(true)
      setFullName('')
      setEmail('')
      setPassword('')
      setConfirmPassword('')
    } catch (submissionError) {
      setError(submissionError instanceof Error ? submissionError.message : 'Unable to create account.')
    } finally {
      setLoading(false)
    }
  }

  if (success) {
    return (
      <div className="admin-auth-shell">
        <div className="auth-visual-panel">
          <div className="auth-overlay" />
          <div className="auth-copy">
            <div className="brand-block light-brand"><PazuriBrand iconSize={58} light /></div>
            <p className="section-kicker dark">Lake Victoria fresh supply</p>
            <h1>Account created successfully.</h1>
          </div>
        </div>

        <div className="auth-form-panel">
          <div className="auth-form-wrap">
            <div className="brand-block auth-brand"><PazuriBrand iconSize={52} /></div>
            <h2>Registration Complete</h2>
            <p className="text-tertiary mb-6">Your administrator account has been created. You can now sign in to access the dashboard.</p>
            <Button variant="primary" size="lg" fullWidth onClick={() => navigate('/admin')}>
              Sign In
            </Button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="admin-auth-shell">
      <div className="auth-visual-panel">
        <div className="auth-overlay" />
        <div className="auth-copy">
          <div className="brand-block light-brand"><PazuriBrand iconSize={58} light /></div>
          <p className="section-kicker dark">Lake Victoria fresh supply</p>
          <h1>Create your administrator account.</h1>
        </div>
      </div>

      <div className="auth-form-panel">
        <div className="auth-form-wrap">
          <div className="brand-block auth-brand"><PazuriBrand iconSize={52} /></div>
          <h2>Admin Registration</h2>
          <form onSubmit={handleSubmit} className="auth-form">
            <Input
              label="Full Name"
              type="text"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              placeholder="Your name"
              required
            />
            <Input
              label="Email"
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="admin@pazurifish.local"
              required
            />
            <Input
              label="Password"
              type={showPassword ? 'text' : 'password'}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="At least 8 characters"
              required
              minLength={8}
              endIcon={
                <button type="button" onClick={() => setShowPassword((current) => !current)} className="text-tertiary hover:text-primary">
                  {showPassword ? <Eye size={18} /> : <Eye size={18} />}
                </button>
              }
            />
            <Input
              label="Confirm Password"
              type={showPassword ? 'text' : 'password'}
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              placeholder="Confirm your password"
              required
              minLength={8}
            />
            {error && <p className="text-error text-sm" role="alert">{error}</p>}
            <Button type="submit" fullWidth size="lg" loading={loading}>
              {loading ? 'Creating account...' : 'Create Account'}
            </Button>
          </form>
          <p className="text-center text-tertiary mt-4 text-sm">
            Already have an account? <button type="button" onClick={() => navigate('/admin')} className="text-primary font-medium hover:underline">Sign in</button>
          </p>
        </div>
      </div>
    </div>
  )
}

function AppRoot() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<StorefrontPage />} />
        <Route path="/categories" element={<Navigate to="/#categories" replace />} />
        <Route path="/shop" element={<Navigate to="/shop/raw-fish-butchery" replace />} />
        <Route path="/products/:productId" element={<ProductDetailPage />} />
        <Route path="/loyalty" element={<Suspense fallback={<div className="empty-state" role="status"><p>Loading loyalty…</p></div>}><LazyLoyaltyPage /></Suspense>} />
        <Route path="/admin" element={<AdminLoginPage />} />
        <Route path="/admin/register" element={<AdminRegisterPage />} />
        <Route path="/admin/dashboard" element={<AdminDashboardPage />} />
        <Route path="/track" element={<OrderTrackingPage />} />
        <Route path="/track/:trackingNumber" element={<OrderTrackingPage />} />
        <Route path="/shop/:categorySlug" element={<Suspense fallback={<div className="empty-state" role="status"><p>Loading category…</p></div>}><LazyCategoryShopPage /></Suspense>} />
        <Route path="/shop/:categorySlug/:servingSlug" element={<Suspense fallback={<div className="empty-state" role="status"><p>Loading category…</p></div>}><LazyCategoryShopPage /></Suspense>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <MobileBottomNavigation />
    </BrowserRouter>
  )
}

export default function App() {
  return <AppRoot />
}

function WhatsAppSection() {
  return (
    <div className="section">
      <div className="page-header">
        <div>
          <p className="section-kicker">WhatsApp</p>
          <h1 className="page-title">WhatsApp Integration</h1>
        </div>
      </div>
      <div className="card">
        <p className="text-tertiary">Customer ordering remains connected to the server-side WhatsApp configuration.</p>
      </div>
    </div>
  )
}
function ReportsSection() {
  return (
    <div className="section">
      <div className="page-header">
        <div>
          <p className="section-kicker">Reports</p>
          <h1 className="page-title">Reports & Analytics</h1>
        </div>
      </div>
      <div className="card">
        <p className="text-tertiary">Reporting reads the live orders and inventory records.</p>
      </div>
    </div>
  )
}
function SettingsSection() {
  const [profile, setProfile] = useState({ full_name: '', email: '', role: '' })
  const [passwords, setPasswords] = useState({ current_password: '', new_password: '' })
  const [message, setMessage] = useState('')
  const [business, setBusiness] = useState({ business_name: '', contact_phone: '', contact_email: '', business_location: '', delivery_information: '', opening_hours: '', website_announcement: '', currency: 'KES', delivery_fee: '0' })

  useEffect(() => {
    const token = localStorage.getItem('pazuri-admin-token')
    fetch(apiUrl('auth/me'), { headers: { Authorization: `Bearer ${token}` } })
      .then((response) => response.ok ? response.json() : { user: null })
      .then((payload) => setProfile(payload.user || { full_name: '', email: '', role: '' }))
    fetch(apiUrl('admin/settings'), { headers: { Authorization: `Bearer ${token}` } })
      .then((response) => response.ok ? response.json() : { settings: {} })
      .then((payload) => setBusiness((current) => ({ ...current, ...payload.settings })))
  }, [])

  const changePassword = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setMessage('')
    const token = localStorage.getItem('pazuri-admin-token')
    const response = await fetch(apiUrl('auth/password'), {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(passwords),
    })
    const payload = await response.json().catch(() => ({}))
    setMessage(response.ok ? payload.message : payload.error || 'Unable to change password.')
    if (response.ok) setPasswords({ current_password: '', new_password: '' })
  }

  return (
    <div className="settings-section">
      <PageHeader
        title="Administrator profile"
        subtitle="Manage your account and business settings"
        kicker="Settings"
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-8">
        <Card className="p-6">
          <h3 className="text-lg font-medium mb-4">Administrator profile</h3>
          <p className="font-medium"><strong>{profile.full_name}</strong></p>
          <p className="text-tertiary">{profile.email}</p>
          <p className="text-tertiary">Role: {profile.role}</p>
        </Card>

        <Card className="p-6">
          <h3 className="text-lg font-medium mb-4">Change password</h3>
          <form onSubmit={changePassword} className="space-y-4">
            <Input
              label="Current password"
              type="password"
              value={passwords.current_password}
              onChange={(e) => setPasswords({...passwords, current_password: e.target.value})}
              required
            />
            <Input
              label="New password"
              type="password"
              minLength={8}
              value={passwords.new_password}
              onChange={(e) => setPasswords({...passwords, new_password: e.target.value})}
              required
            />
            {message && <p className={message.startsWith('Unable') ? 'text-error' : 'text-success'}>{message}</p>}
            <Button type="submit" fullWidth>Update password</Button>
          </form>
        </Card>
      </div>

      <Card className="p-6">
        <h3 className="text-lg font-medium mb-6">Business settings</h3>
        <form className="grid grid-cols-1 md:grid-cols-2 gap-4" onSubmit={async (event) => {
          event.preventDefault()
          const token = localStorage.getItem('pazuri-admin-token')
          const response = await fetch(apiUrl('admin/settings'), {
            method: 'PUT',
            headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
            body: JSON.stringify(business),
          })
          const payload = await response.json().catch(() => ({}))
          setMessage(response.ok ? 'Business settings saved.' : payload.error || 'Unable to save settings.')
        }}>
          <Input label="Business name" value={business.business_name} onChange={(e) => setBusiness({...business, business_name: e.target.value})} />
          <Input label="Contact phone" value={business.contact_phone} onChange={(e) => setBusiness({...business, contact_phone: e.target.value})} />
          <Input label="Contact email" value={business.contact_email} onChange={(e) => setBusiness({...business, contact_email: e.target.value})} />
          <Input label="Business location" value={business.business_location} onChange={(e) => setBusiness({...business, business_location: e.target.value})} />
          <Input label="Opening hours" value={business.opening_hours} onChange={(e) => setBusiness({...business, opening_hours: e.target.value})} />
          <Input label="Delivery fee" value={business.delivery_fee} onChange={(e) => setBusiness({...business, delivery_fee: e.target.value})} />
          <Input label="Currency" value={business.currency} onChange={(e) => setBusiness({...business, currency: e.target.value})} />
          <div className="form-group md:col-span-2">
            <label className="form-label">Delivery information</label>
            <Textarea rows={3} value={business.delivery_information} onChange={(e) => setBusiness({...business, delivery_information: e.target.value})} />
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Website announcement</label>
            <Textarea rows={2} value={business.website_announcement} onChange={(e) => setBusiness({...business, website_announcement: e.target.value})} />
          </div>
          <div className="md:col-span-2 flex justify-end pt-4 border-t">
            <Button type="submit">Save business settings</Button>
          </div>
        </form>
      </Card>
    </div>
  )
}

function AdminProfileSection() {
  return <SettingsSection />
}
