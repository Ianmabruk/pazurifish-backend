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
  Pause,
  Radio,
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
  Newspaper,
  TrendingUp,
  TrendingDown,
  DollarSign as DollarSignIcon,
  UserCheck,
  UserRound,
  UserSearch,
  User,
  Box,
  FileText,
  Bell,
  Layers,
  SlidersHorizontal,
  Activity,
  Shield,
  ClipboardList,
  Printer,
  Utensils,
  GripVertical,
  Monitor,
  Smartphone,
  Save,
} from 'lucide-react'
import { FaFacebookF, FaInstagram, FaTiktok } from 'react-icons/fa6'
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import './App.css'
import './admin-dashboard-new.css'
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
  PageHeader,
  Container,
  Section,
  Table,
  PaymentSuccessAnimation,
  CheckoutPrintingAnimation,
  FloatingMobileNav,
} from './components/SharedComponents'
import {
  apiUrl,
  categorySlugFor,
  clearApiCache,
  DEFAULT_SHOP_CATEGORIES,
  APPROVED_PRODUCT_CATEGORIES,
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
  walletApi,
  loyaltyApi,
  type CartItem,
  type Category,
  type DeliveryDestination,
  type DeliveryZone,
  type Deal,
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
import { ApiError, type AdminOverviewReport } from './lib/api'
import { PrivacyConsent } from './components/PrivacyConsent'
import { PRIVACY_CONSENT_EVENT } from './lib/privacy-consent'
import { formatKenyanPhone, normalizeKenyanPhone, toKenyanNationalInput } from './lib/phone'
import { getLegalSessionId } from './lib/legal-session'
import { chunkProductIds } from './lib/product-delete-batches'

const LazyCategoryShopPage = lazy(() => import('./storefront/CategoryShopPage'))
const LazyLoyaltyPage = lazy(() => import('./storefront/LoyaltyPage'))
const LazyOffersPage = lazy(() => import('./storefront/OffersPage'))
const LazyDealsOfTheWeekPage = lazy(() => import('./storefront/DealsOfTheWeekPage'))

// Uploads an administrator-selected image file to Cloudinary via the backend
// and returns the secure image URL. Usable from any dashboard section.
async function uploadAdminImage(file: File): Promise<string> {
  const token = localStorage.getItem('pazuri-admin-token')
  if (!token) throw new Error('Administrator session is missing.')
  const formData = new FormData()
  formData.append('file', file)
  const response = await fetch(apiUrl('admin/uploads'), {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` },
    body: formData,
  })
  const payload = await response.json()
  if (!response.ok) throw new Error(payload.error || 'Upload failed')
  return payload.image_url || payload.url
}

type HeroSlide = {
  image_url: string;
  intro: string;
  heading: string;
  description: string;
  cta_label: string;
  cta_url: string;
  product_id?: number;
};

type AdminHeroSlide = HeroContent & {
  id: number;
  sort_order?: number;
  is_published?: boolean;
  image_name?: string;
  text_alignment?: string;
  alt_text?: string;
  product_id?: number | null;
}

const defaultHero = {
  intro: 'Sourced from Lake Victoria',
  heading: 'Fresh delivery every day',
  description: 'Order your fresh fish online and enjoy convenient delivery straight to your doorstep.',
  image_url: '/images/products/fresh-fish.jpg',
  cta_label: 'Shop Now',
  cta_url: '/shop',
};

function StorefrontPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { pathname, hash } = location
  const [query, setQuery] = useState('')
  const [basketOpen, setBasketOpen] = useState(false)
  const [heroIndex, setHeroIndex] = useState(0)
  const [offers, setOffers] = useState<Offer[]>([])
  const [offersLoading, setOffersLoading] = useState(true)
  const [offersError, setOffersError] = useState(false)
  const [offersRetryCount, setOffersRetryCount] = useState(0)
  const [deals, setDeals] = useState<Deal[]>([])
  const [products, setProducts] = useState<Product[]>([])
  const [productsLoading, setProductsLoading] = useState(true)
  const [productsError, setProductsError] = useState(false)
  const [heroSlides, setHeroSlides] = useState<HeroSlide[]>([])
  const [heroSwipeStart, setHeroSwipeStart] = useState<number | null>(null)
  const [homepageCategories, setHomepageCategories] = useState<HomepageCategory[]>(DEFAULT_SHOP_CATEGORIES)
  const [businessPhone, setBusinessPhone] = useState('+254792198117')
  const [featuredMenu, setFeaturedMenu] = useState<FeaturedMenuConfig | null>(null)
  const [featuredMenuLoading, setFeaturedMenuLoading] = useState(true)
  const [cart, setCart] = useState<CartItem[]>(() => {
    return readCartItems()
  })
  const [checkoutOpen, setCheckoutOpen] = useState(false)
  const [checkoutForm, setCheckoutForm] = useState({
    name: '',
    phone: '',
  })
  const [deliveryZones, setDeliveryZones] = useState<DeliveryZone[]>([])
  const [allDeliveryDestinations, setAllDeliveryDestinations] = useState<DeliveryDestination[]>([])
  const [deliveryDestinations, setDeliveryDestinations] = useState<DeliveryDestination[]>([])
  const [selectedDestination, setSelectedDestination] = useState<DeliveryDestination | null>(null)
  const [destinationListOpen, setDestinationListOpen] = useState(false)
  const [deliveryLocationsLoading, setDeliveryLocationsLoading] = useState(false)
  const [searchTerm, setSearchTerm] = useState('')
  const [locationSuggestions, setLocationSuggestions] = useState<Array<{
    place_id: string
    display_name: string
    latitude: number
    longitude: number
    address_type: string
  }>>([])
  const [locationSearchLoading, setLocationSearchLoading] = useState(false)
  const [locationSearchError, setLocationSearchError] = useState('')
  const [gpsDestination, setGpsDestination] = useState<{
    place_id: string
    display_name: string
    address: string
    latitude: number
    longitude: number
  } | null>(null)
  const [buildingLocationDetails, setBuildingLocationDetails] = useState(() => {
    if (typeof window === 'undefined') return ''
    return window.localStorage.getItem('pazuri-checkout-building-details') || ''
  })
  const [deliveryFee, setDeliveryFee] = useState<number | null>(null)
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
  const [checkoutWalletBalance, setCheckoutWalletBalance] = useState<number | null>(null)
  const [checkoutWalletError, setCheckoutWalletError] = useState('')
  const [usePrepaidBalance, setUsePrepaidBalance] = useState(false)
  const [termsAcknowledged, setTermsAcknowledged] = useState(false)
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
  const [cartAnimationKey, setCartAnimationKey] = useState(0)
  const deliveryDropdownRef = useRef<HTMLDivElement>(null)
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
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && menuOpen) {
        setMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [menuOpen])

  const hero = heroSlides[heroIndex]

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
    if (window.location.hash === '#basket') setBasketOpen(true)
    if (window.location.hash === '#checkout') {
      setBasketOpen(false)
      setCheckoutOpen(true)
    }
  }, [])

  useEffect(() => {
    if (hash === '#categories') {
      window.requestAnimationFrame(() => {
        document.getElementById('categories')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      })
    }
  }, [hash])

  useEffect(() => {
    if (!checkoutOpen) {
      setDestinationListOpen(false)
      return
    }
    let active = true
    setTermsAcknowledged(false)
    setUsePrepaidBalance(false)
    setCheckoutWalletBalance(null)
    setCheckoutWalletError('')
    let loadedDeliveryZones: DeliveryZone[] = []
    setDeliveryLocationsLoading(true)
    publicApi.delivery.zones()
      .then(({ zones }) => {
        loadedDeliveryZones = zones
        if (active) setDeliveryZones(zones)
        return publicApi.delivery.destinations()
      })
      .then(({ destinations }) => {
        if (active) {
          setAllDeliveryDestinations(destinations)
          setDeliveryDestinations(destinations)
        }
        // Restore a previously selected destination across refreshes.
        const saved = localStorage.getItem('pazuri-checkout-destination')
        if (saved) {
          try {
            const destination = JSON.parse(saved)
            const found = destinations.find((d) => d.id === destination.id)
            if (found) {
              setSelectedDestination(found)
              setSearchTerm(found.name)
              const zone = loadedDeliveryZones.find((item) => item.id === found.zone_id)
              const feeValue = found.fee_kes ?? zone?.fee_kes
              const fee = Number(feeValue)
              setDeliveryFee(feeValue !== undefined && feeValue !== null && Number.isFinite(fee) && fee >= 0 ? fee : null)
            }
          } catch { /* ignore malformed saved destination */ }
        }
      })
      .catch((error: unknown) => {
        if (active) setCheckoutError(error instanceof Error ? error.message : 'Unable to load delivery locations.')
      })
      .finally(() => {
        if (active) setDeliveryLocationsLoading(false)
      })
    const token = localStorage.getItem('pazuri-loyalty-token') || ''
    setCheckoutLoyaltyToken(token)
    setCheckoutLoyalty(null)
    setCheckoutLoyaltyError('')
    setPointsToRedeem('')
    if (token) {
      walletApi.getBalance(token)
        .then(({ wallet }) => {
          if (active) setCheckoutWalletBalance(Number(wallet.balance || 0))
        })
        .catch((error: unknown) => {
          if (active) setCheckoutWalletError(error instanceof Error ? error.message : 'Unable to load your prepaid balance.')
        })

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
    } else {
      setCheckoutLoyaltyLoading(false)
    }

    return () => { active = false }
  }, [checkoutOpen])

  useEffect(() => {
    if (!destinationListOpen) return
    const handlePointerDown = (event: PointerEvent) => {
      if (deliveryDropdownRef.current && !deliveryDropdownRef.current.contains(event.target as Node)) {
        setDestinationListOpen(false)
      }
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setDestinationListOpen(false)
    }
    document.addEventListener('pointerdown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [destinationListOpen])

  useEffect(() => {
    const loadContent = async () => {
      setProductsLoading(true)
      const results = await Promise.allSettled([
        publicApi.products.list({ per_page: 20 }),
        publicApi.hero.get(),
        publicApi.categories.homepage(),
        publicApi.deals.list(),
        publicApi.settings.get(),
      ])
      const [productsResult, heroResult, categoriesResult, dealsResult, settingsResult] = results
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
            cta_label: slide.cta_label || 'Shop Now',
            cta_url: slide.cta_url || '/shop',
            product_id: slide.product_id,
          }))
          setHeroSlides(mappedSlides)
        } else {
          setHeroSlides([])
        }
      } else {
        console.error('Unable to load homepage hero content.', heroResult.reason)
        setHeroSlides([])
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
        if (settings?.featured_menu_config) {
          try {
            const parsed = typeof settings.featured_menu_config === 'string' 
              ? JSON.parse(settings.featured_menu_config) 
              : settings.featured_menu_config
            setFeaturedMenu(parsed as FeaturedMenuConfig)
          } catch (e) {
            console.error('Failed to parse featured_menu_config:', e)
          }
        }
        setFeaturedMenuLoading(false)
      } else {
        setFeaturedMenuLoading(false)
      }
    }

    void loadContent()
  }, [productsRetryCount])

  // Listen for featured menu updates from admin
  useEffect(() => {
    const handleMenuUpdate = (event: CustomEvent<FeaturedMenuConfig>) => {
      setFeaturedMenu(event.detail)
    }
    window.addEventListener('pazuri-menu-updated', handleMenuUpdate as EventListener)
    return () => window.removeEventListener('pazuri-menu-updated', handleMenuUpdate as EventListener)
  }, [])

  useEffect(() => {
    let active = true
    setOffersLoading(true)
    publicApi.offers.list()
      .then(({ offers: returnedOffers }) => {
        if (!Array.isArray(returnedOffers)) throw new Error('Offers API returned an unexpected response.')
        if (!active) return
        setOffers(returnedOffers.filter((offer) => offer.id !== 0 && offer.is_published !== false))
        setOffersError(false)
      })
      .catch((error: unknown) => {
        if (!active) return
        console.error('Unable to load active offers.', error)
        setOffers([])
        setOffersError(true)
      })
      .finally(() => {
        if (active) setOffersLoading(false)
      })
    return () => { active = false }
  }, [offersRetryCount])

  const liveOfferCards = useMemo(() => offers.flatMap((offer) => {
    const product = products.find((item) => item.id === offer.product_id)
    const promoPrice = Number(offer.promo_price ?? 0)
    const originalPrice = Number(offer.original_price ?? 0)
    if (product?.demo_only) return []
    if (product && (promoPrice <= 0 || originalPrice <= promoPrice)) return []
    return [{ ...offer, product, demo_only: false }]
  }), [offers, products])

  const offerCards = useMemo(() => liveOfferCards.slice(0, 4), [liveOfferCards])
  const featuredOffer = offerCards[0]
  const featuredOfferProduct = featuredOffer?.product
  const featuredOfferDiscount = featuredOffer?.discount_value ?? 0
  const featuredOfferOriginalPrice = featuredOffer?.original_price ?? 0
  const featuredOfferPromoPrice = featuredOffer?.promo_price ?? 0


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
  const payableBeforePrepaid = Math.max(0, subtotal + (deliveryFee ?? 0) - loyaltyDiscount)
  const prepaidApplied = usePrepaidBalance && checkoutWalletBalance !== null
    ? Math.min(checkoutWalletBalance, payableBeforePrepaid)
    : 0
  const remainingAfterPrepaid = Math.max(0, payableBeforePrepaid - prepaidApplied)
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
    setCartAnimationKey((current) => current + 1)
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

  const handleDestinationSearch = (term: string) => {
    const t = term.toLowerCase().trim()
    setSelectedDestination(null)
    setGpsDestination(null)
    setDeliveryFee(null)
    localStorage.removeItem('pazuri-checkout-destination')
    if (!t) {
      setDeliveryDestinations(allDeliveryDestinations)
      setLocationSuggestions([])
      setLocationSearchError('')
      return
    }
    setDeliveryDestinations(
      allDeliveryDestinations.filter((d) =>
        (d.name || '').toLowerCase().includes(t) ||
        (d.corridor || '').toLowerCase().includes(t) ||
        (d.address || '').toLowerCase().includes(t) ||
        (d.type || '').toLowerCase().includes(t)
      )
    )
    setLocationSearchLoading(true)
    setLocationSearchError('')
    publicApi.delivery.search(term, 8)
      .then(({ suggestions }) => {
        setLocationSuggestions(Array.isArray(suggestions) ? suggestions : [])
      })
      .catch((error: unknown) => {
        setLocationSuggestions([])
        setLocationSearchError(error instanceof Error ? error.message : 'Destination search is temporarily unavailable.')
      })
      .finally(() => setLocationSearchLoading(false))
  }

  const selectDestination = (destination: DeliveryDestination) => {
    setCheckoutError('')
    setSelectedDestination(destination)
    setGpsDestination(null)
    setDestinationListOpen(false)
    setSearchTerm(destination.name)
    const zone = deliveryZones.find((z) => z.id === destination.zone_id)
    const feeValue = destination.fee_kes ?? zone?.fee_kes
    const fee = Number(feeValue)
    setDeliveryFee(feeValue !== undefined && feeValue !== null && Number.isFinite(fee) && fee >= 0 ? fee : null)
    localStorage.setItem('pazuri-checkout-destination', JSON.stringify({ ...destination, zone }))
  }

  const selectGpsDestination = (suggestion: {
    place_id: string
    display_name: string
    latitude: number
    longitude: number
    address_type: string
  }) => {
    setCheckoutError('')
    setSelectedDestination(null)
    setGpsDestination({
      place_id: suggestion.place_id,
      display_name: suggestion.display_name,
      address: suggestion.display_name,
      latitude: suggestion.latitude,
      longitude: suggestion.longitude,
    })
    setSearchTerm(suggestion.display_name)
    setDestinationListOpen(false)
    setDeliveryFee(null)
    publicApi.delivery.calculate({
      latitude: suggestion.latitude,
      longitude: suggestion.longitude,
      destination_name: suggestion.display_name,
      destination_address: suggestion.display_name,
    }).then((result) => {
      if (!result.success) throw new Error(result.error || 'This destination is outside the delivery area.')
      setDeliveryFee(Number(result.delivery_fee || 0))
      setCheckoutError('')
    }).catch((error: unknown) => {
      setDeliveryFee(null)
      setCheckoutError(error instanceof Error ? error.message : 'Unable to calculate the delivery fee.')
    })
  }

  const handleCheckoutSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const customerName = checkoutForm.name.trim()
    if (checkoutSubmitting || !customerName || !checkoutForm.phone.trim()) return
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
    if ((!selectedDestination && !gpsDestination) || !searchTerm.trim()) {
      setCheckoutError('Choose a recognized apartment, estate or landmark so we can calculate the correct delivery fee.')
      return
    }
    if (deliveryFee === null) {
      setCheckoutError('We could not determine the delivery fee. Choose another listed location or contact us to confirm delivery availability.')
      return
    }
    if (!termsAcknowledged) {
      setCheckoutError('Accept the Terms and Conditions before placing your order.')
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
      const legalResponse = await fetch(apiUrl('legal/session/accept'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: getLegalSessionId(),
          terms_version: '1.0',
          accepted: true,
        }),
      })
      if (!legalResponse.ok) {
        const legalPayload = await legalResponse.json().catch(() => ({}))
        throw new Error(legalPayload.error || 'Accept the Terms and Conditions before placing your order.')
      }
      const payload = await publicApi.orders.create({
        idempotency_key: checkoutIdempotencyRef.current,
        session_id: getLegalSessionId(),
        privacy_acknowledged: true,
        use_prepaid_balance: usePrepaidBalance,
        items: cart.map((item) => ({ product_id: item.id, quantity: item.quantity })),
        delivery_area: gpsDestination
          ? gpsDestination.display_name
          : deliveryZones.find((z) => z.id === selectedDestination?.zone_id)?.name || selectedDestination?.name || '',
        delivery_zone: gpsDestination
          ? ''
          : deliveryZones.find((z) => z.id === selectedDestination?.zone_id)?.name || '',
        destination_name: gpsDestination?.display_name || selectedDestination?.name || '',
        destination_type: gpsDestination ? 'gps' : selectedDestination?.type,
        destination_address: gpsDestination?.address || selectedDestination?.address,
        additional_location_details: searchTerm.trim(),
        building_location_details: buildingLocationDetails.trim(),
        dispatch_hub: gpsDestination
          ? ''
          : deliveryZones.find((z) => z.id === selectedDestination?.zone_id)?.dispatch_hub || '',
        destination_id: gpsDestination ? undefined : selectedDestination?.id,
        ...(gpsDestination ? {
          latitude: gpsDestination.latitude,
          longitude: gpsDestination.longitude,
        } : {}),
        customer: {
          name: customerName,
          phone: normalizedPhone,
          address: gpsDestination?.address || selectedDestination?.address,
          location: gpsDestination?.display_name || deliveryZones.find((z) => z.id === selectedDestination?.zone_id)?.name || selectedDestination?.name,
          instructions: searchTerm.trim(),
          building_location_details: buildingLocationDetails.trim(),
        },
        ...(parsedPointsToRedeem > 0 ? { loyalty_points: parsedPointsToRedeem } : {}),
      }, checkoutLoyaltyToken || undefined)

      const order = payload.order
      let paymentStatus = order.payment_status
      let paymentMethod = 'M-Pesa'
      try {
        const paymentPayload = await publicApi.payments.initiate(order.id, normalizedPhone)
        paymentStatus = paymentPayload.order_payment_status || paymentStatus
      } catch (paymentError) {
        setCheckoutError(
          paymentError instanceof Error
            ? paymentError.message
            : 'The order was created, but M-Pesa payment could not be initiated.'
        )
      }
      const orderItems = order.items.map((item) => ({
        name: item.product_name,
        quantity: item.quantity,
        price: item.unit_price,
      }))

      setCart([])
      checkoutIdempotencyRef.current = ''
      setCheckoutOpen(false)
      setCheckoutForm({
        name: '',
        phone: '',
      })
      setSelectedDestination(null)
      setGpsDestination(null)
      setSearchTerm('')
      setDeliveryFee(null)
      setTermsAcknowledged(false)
      setUsePrepaidBalance(false)
      setBuildingLocationDetails('')
      localStorage.removeItem('pazuri-checkout-destination')
      localStorage.removeItem('pazuri-checkout-building-details')
      setBasketOpen(false)
      setPaymentSuccess({
        show: true,
        status: 'success',
        orderNumber: order.order_number,
        trackingNumber: order.tracking_number,
        items: orderItems,
        total: order.total,
        discount: order.discount,
        paymentStatus,
        paymentMethod,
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

        <label className="header-search">
          <Search size={16} />
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search products" aria-label="Search products" />
        </label>

        <nav className="main-nav" aria-label="Primary navigation" ref={menuRef}>
          <div className="menu-dropdown" role="menubar">
            <button
              type="button"
              className="menu-button"
              aria-label={menuOpen ? "Close menu" : "Open menu"}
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
            </button>
            {menuOpen && (
              <div className="menu-dropdown-panel is-open" role="menu" aria-label="Storefront links" onKeyDown={(event) => {
                if (event.key === 'Escape') setMenuOpen(false)
              }}>
                <button
                  type="button"
                  className="menu-close-button"
                  onClick={() => setMenuOpen(false)}
                  aria-label="Close navigation menu"
                >
                  <X size={20} strokeWidth={2} />
                </button>
                <Link
                  to="/"
                  className="menu-dropdown-item"
                  role="menuitem"
                  onClick={() => setMenuOpen(false)}
                >
                  <Home size={16} />
                  <span>Home</span>
                </Link>
                <Link
                  to="/shop/raw-fish-butchery"
                  className="menu-dropdown-item"
                  role="menuitem"
                  onClick={() => setMenuOpen(false)}
                >
                  <ShoppingBag size={16} />
                  <span>Shop</span>
                </Link>
                <Link
                  to="/offers"
                  className="menu-dropdown-item"
                  role="menuitem"
                  onClick={() => setMenuOpen(false)}
                >
                  <Tag size={16} />
                  <span>Offers</span>
                </Link>
                <Link
                  to="/deals-of-the-week"
                  className="menu-dropdown-item"
                  role="menuitem"
                  onClick={() => setMenuOpen(false)}
                >
                  <Star size={16} />
                  <span>Deals of the Week</span>
                </Link>
                <Link
                  to="/loyalty"
                  className="menu-dropdown-item"
                  role="menuitem"
                  onClick={() => setMenuOpen(false)}
                >
                  <Gift size={16} />
                  <span>Rewards</span>
                </Link>
                <Link
                  to="/blog"
                  className="menu-dropdown-item"
                  role="menuitem"
                  onClick={() => setMenuOpen(false)}
                >
                  <Newspaper size={16} />
                  <span>Blog</span>
                </Link>
                <Link
                  to="/account"
                  className="menu-dropdown-item"
                  role="menuitem"
                  onClick={() => setMenuOpen(false)}
                >
                  <UserRound size={16} />
                  <span>Account</span>
                </Link>
              </div>
            )}
          </div>
        </nav>

        <button type="button" aria-label="Open shopping cart" className="basket-button" onClick={() => setBasketOpen((open) => open ? open : true)}>
          <ShoppingCart key={`cart-icon-${cartAnimationKey}`} className="cart-icon" size={23} strokeWidth={2} aria-hidden="true" />
          {totalItems > 0 ? <span key={`cart-count-${cartAnimationKey}`} className="cart-count" aria-label={`${totalItems} items in basket`}>{totalItems}</span> : null}
        </button>
      </header>

      <main>
        {heroSlides.length > 0 ? (
          <section className="hero-section freshco-hero" onTouchStart={(event) => setHeroSwipeStart(event.touches[0]?.clientX ?? null)} onTouchEnd={(event) => {
            if (heroSwipeStart === null) return
            const end = event.changedTouches[0]?.clientX ?? heroSwipeStart
            const distance = end - heroSwipeStart
            if (Math.abs(distance) > 45) setHeroIndex((current) => distance < 0 ? (current + 1) % heroSlides.length : (current - 1 + heroSlides.length) % heroSlides.length)
            setHeroSwipeStart(null)
          }}>
            <div className="hero-copy freshco-hero-copy">
              <p className="hero-animated-line hero-line-one">
                {hero!.intro.split(' ').map((word, index) => (
                  <span key={`${word}-${index}`} style={{ animationDelay: `${index * 90}ms` }}>{word}</span>
                ))}
              </p>
              <h1 className="hero-animated-line hero-line-two">
                {hero!.heading.split(' ').map((word, index) => (
                  <span key={`${word}-${index}`} style={{ animationDelay: `${700 + index * 90}ms` }}>{word}</span>
                ))}
              </h1>
              <p className="hero-animated-line hero-line-three">
                {hero!.description.split(' ').map((word, index) => (
                  <span key={`${word}-${index}`} style={{ animationDelay: `${1400 + index * 50}ms` }}>{word}</span>
                ))}
              </p>
              <button
                type="button"
                className="hero-shop-link"
                onClick={() => {
                  if (hero!.product_id) {
                    const linkedProduct = products.find((p) => p.id === hero!.product_id)
                    if (linkedProduct) {
                      navigate(`/shop/${categorySlugFor(linkedProduct.category)}`)
                    } else {
                      navigate(hero!.cta_url || '/shop')
                    }
                  } else {
                    navigate(hero!.cta_url || '/shop')
                  }
                }}
              >
                {hero!.cta_label || 'Shop Now'} <ArrowRight size={15} />
              </button>
            </div>
            <div className="freshco-hero-images" aria-label="Pazuri Fish hero slideshow">
              {heroSlides.map((slide, index) => (
                <StorefrontImage
                  key={`${slide.image_url}-${index}`}
                  className={index === heroIndex ? 'hero-slide active' : 'hero-slide'}
                  source={slide.image_url}
                  alt={index === heroIndex ? 'Fresh seafood from Pazuri Fish' : ''}
                  loading={index === 0 ? 'eager' : 'lazy'}
                  fetchPriority={index === 0 ? 'high' : 'auto'}
                  sizes="100vw"
                />
              ))}
            </div>
          </section>
        ) : (
          <section className="hero-section freshco-hero hero-empty" aria-label="Featured content">
            <div className="hero-copy freshco-hero-copy">
              <p className="hero-animated-line hero-line-one">Fresh from Lake Victoria</p>
              <h1 className="hero-animated-line hero-line-two">Pazuri Fish</h1>
              <p className="hero-animated-line hero-line-three">Quality fish, delivered to your door.</p>
              <button
                type="button"
                className="hero-shop-link"
                onClick={() => navigate('/shop/raw-fish-butchery')}
              >
                Shop Now <ArrowRight size={15} />
              </button>
            </div>
          </section>
        )}

        {/* CATEGORY GRID - Redesigned */}
        <section className="category-grid-section" id="categories" aria-label="Product categories">
          <div className="category-grid-heading">
            <h2>Categories</h2>
            <button type="button" className="category-grid-view-all" onClick={() => navigate('/shop')}>View All</button>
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
          {offersLoading ? (
            <div className="offers-banner" role="status">Loading current offers…</div>
          ) : offersError ? (
            <div className="offers-banner offers-error" role="alert">
              <div>
                <h3>Offers are temporarily unavailable</h3>
                <p>We couldn’t load current offers. Please try again.</p>
                <button type="button" className="offers-banner-btn" onClick={() => {
                  clearApiCache()
                  setOffersRetryCount((count) => count + 1)
                }}>Try again</button>
              </div>
            </div>
          ) : featuredOffer ? (
            <article className="offers-banner" aria-labelledby="offers-banner-heading">
              <StorefrontImage
                className="offers-banner-image"
                source={featuredOffer.image_url || featuredOffer.product?.image_url}
                alt=""
                aria-hidden="true"
                fallback={defaultHero.image_url}
                sizes="100vw"
              />
              <div className="offers-banner-content">
                <span className="offers-banner-kicker">{featuredOffer.badge || 'SPECIAL OFFER'}</span>
                <h2 id="offers-banner-heading">{featuredOffer.title || featuredOffer.product?.name}</h2>
                <p>{featuredOffer.description}</p>
                {featuredOfferDiscount > 0 ? (
                  <p className="percentage numeric-text">SAVE {formatPercentage(featuredOfferDiscount)}</p>
                ) : featuredOfferOriginalPrice > featuredOfferPromoPrice ? (
                  <p className="percentage numeric-text">
                    SAVE {formatPercentage(Math.round((1 - featuredOfferPromoPrice / featuredOfferOriginalPrice) * 100))}
                  </p>
                ) : null}
                {featuredOfferProduct ? (
                  <button
                    type="button"
                    className="offers-banner-btn"
                    onClick={() => addToCart(featuredOfferProduct)}
                  >
                    {recentlyAddedId === featuredOfferProduct.id ? 'Added to Basket' : 'Add to Cart'}
                    <ShoppingBasket size={14} />
                  </button>
                ) : (
                  <a className="offers-banner-btn" href="#shop">Browse Products <ArrowRight size={14} /></a>
                )}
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

        {/* DEALS SECTION - Redesigned */}
        <section className="deals-section-redesigned" id="deals" aria-label="Deals of the Week">
          <div className="deals-section-heading">
            <h2>Deals of the Week</h2>
          </div>
          <div className="deals-list-new">
            {deals.slice(0, 4).map((deal) => {
              const linkedProduct = (deal.product_ids || [])
                .map((productId) => products.find((item) => item.id === productId))
                .find((product): product is Product => Boolean(product))
              const promoPrice = Number(deal.deal_price ?? 0)
              const originalPrice = Number(deal.original_price ?? (linkedProduct ? getProductPricing(linkedProduct).price : 0))
              const discount = originalPrice > promoPrice && promoPrice > 0
                ? Math.round((1 - promoPrice / originalPrice) * 100)
                : 0
              const displayPrice = promoPrice > 0 ? promoPrice : originalPrice

              return (
                <article className="deal-card-new" key={deal.id}>
                  <div className="deal-card-image">
                    <StorefrontImage
                      source={deal.image_url || linkedProduct?.image_url || linkedProduct?.image}
                      alt={deal.title || 'Pazuri deal'}
                      sizes="100px"
                    />
                  </div>
                  <div className="deal-card-info">
                    {discount > 0 && <span className="deal-badge">SAVE {discount}%</span>}
                    <h3 className="deal-card-name">{deal.title}</h3>
                    <p className="deal-card-desc">{deal.description || ''}</p>
                    <div className="deal-card-price-row">
                      <strong className="deal-card-price">{formatKsh(displayPrice)}</strong>
                      {originalPrice > displayPrice && <del className="deal-card-original-price">{formatKsh(originalPrice)}</del>}
                      {discount > 0 && <span className="deal-card-discount">{discount}% off</span>}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="deal-card-add-btn"
                    onClick={() => {
                      if (linkedProduct) addToCart({ ...linkedProduct, price: displayPrice, selling_price: displayPrice })
                    }}
                    disabled={!linkedProduct || linkedProduct.is_available === false || Number(linkedProduct.stock_quantity ?? 0) <= 0}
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

        {/* FEATURED MENU SECTION */}
        <section className="featured-menu-section" id="featured-menu" aria-label="Our Best Sellers & Combos">
          {featuredMenuLoading ? (
            <div className="featured-menu-loading" role="status">
              <div className="loading-skeleton header-skeleton" />
              <div className="loading-skeleton title-skeleton" />
              <div className="loading-skeleton grid-skeleton">
                <div className="loading-skeleton card-skeleton" />
                <div className="loading-skeleton card-skeleton" />
              </div>
              <div className="loading-skeleton grid-skeleton">
                <div className="loading-skeleton card-skeleton" />
                <div className="loading-skeleton card-skeleton" />
              </div>
              <div className="loading-skeleton footer-skeleton" />
            </div>
          ) : featuredMenu ? (
            <>
              <div className="featured-menu-header">
                <PazuriBrand iconSize={56} className="featured-menu-brand" />
                <p className="featured-menu-tagline">{featuredMenu.delivery_tagline}</p>
              </div>
              <h2 className="featured-menu-title">{featuredMenu.section_title}</h2>
              <div className="featured-menu-grid">
                {(() => {
                  const activeItems = featuredMenu.items
                    .filter(item => item.visible && item.name.trim() && item.price > 0)
                    .sort((a, b) => (a.display_order || 999) - (b.display_order || 999))
                    .slice(0, 4)
                  
                  return activeItems.length > 0 ? (
                    activeItems.map((item) => (
                      <article key={item.id} className="featured-menu-card">
                        <div className="featured-menu-image-wrap">
                          {item.image_url ? (
                            <img src={item.image_url} alt={item.name} className="featured-menu-image" loading="lazy" />
                          ) : (
                            <div className="featured-menu-image placeholder">🍽️</div>
                          )}
                        </div>
                        <div className="featured-menu-info">
                          <h3 className="featured-menu-name">{item.name}</h3>
                          <p className="featured-menu-price">Ksh {item.price.toLocaleString()}</p>
                        </div>
                      </article>
                    ))
                  ) : (
                    <div className="featured-menu-empty" style={{ gridColumn: '1 / -1' }}>
                      <p>No featured meals available at the moment.</p>
                    </div>
                  )
                })()}
              </div>
              <div className="featured-menu-footer">
                <button
                  type="button"
                  className="featured-menu-cta"
                  onClick={() => navigate(featuredMenu.cta_url || '/shop')}
                >
                  {featuredMenu.cta_text || 'Shop All Meals →'}
                </button>
                <p className="featured-menu-footer-note">{featuredMenu.footer_note}</p>
              </div>
            </>
          ) : (
            <div className="featured-menu-empty-state">
              <p>Featured menu is not configured yet.</p>
            </div>
          )}
        </section>
      </main>

      <footer className="site-footer freshco-footer" id="contact">
        <div className="footer-brand"><Link className="brand-block" to="#top"><PazuriBrand /></Link><p>Fresh Delivery Every Day</p></div>
        <div className="footer-links"><h4>Explore</h4><ul><li><Link to="/">Home</Link></li><li><Link to="/shop/raw-fish-butchery">Shop</Link></li><li><Link to="/loyalty">My Rewards</Link></li><li><Link to="/categories">Categories</Link></li><li><Link to="#offers">Offers</Link></li></ul></div>
        <div className="footer-contact"><h4>Contact</h4><ul><li><Phone size={15} /><a className="phone-number" href={`tel:${normalizeKenyanPhone(businessPhone) || businessPhone}`}>{formatKenyanPhone(businessPhone)}</a></li><li><MapPin size={15} /><span>Soleri Apartments, Shop No. 3, Maboko Road, Langata, Nairobi</span></li></ul></div>
        <div className="footer-actions"><h4>Follow Us</h4><div className="social-links"><a href="https://www.tiktok.com/@pazurifish?_r=1&_t=ZS-9CAD7R0dJLB" target="_blank" rel="noopener noreferrer" aria-label="Visit Pazuri Fish on TikTok"><FaTiktok aria-hidden="true" /></a><a href="https://www.facebook.com" target="_blank" rel="noopener noreferrer" aria-label="Facebook"><FaFacebookF aria-hidden="true" /></a><a href="https://www.instagram.com/pazurifish?avpt=MW04Mzk1ejU3bnp6aw==" target="_blank" rel="noopener noreferrer" aria-label="Visit Pazuri Fish on Instagram"><FaInstagram aria-hidden="true" /></a></div></div>
        <div className="copyright-bar"><span>© <span className="year-value">2026</span> Pazuri Fish. All rights reserved.</span><div><Link to="/privacy-policy">Privacy Policy</Link><button type="button" className="privacy-settings-link" onClick={() => window.dispatchEvent(new Event(PRIVACY_CONSENT_EVENT))}>Privacy Settings</button><Link to="/terms-and-conditions">Terms and Conditions</Link></div></div>
      </footer>

      {basketOpen ? <button type="button" className="basket-overlay" aria-label="Dismiss basket overlay" onClick={() => setBasketOpen(false)} /> : null}
      <aside className={basketOpen ? 'basket-drawer open' : 'basket-drawer'} id="basket" aria-live="polite" aria-hidden={!basketOpen} inert={!basketOpen}>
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
          <div className="basket-empty"><p>Your basket is empty.</p><button type="button" className="brand-action-button" onClick={() => setBasketOpen(false)}>Continue Shopping</button></div>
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
              <div><span>Subtotal</span><strong className="numeric">{formatKsh(subtotal)}</strong></div>
              <button type="button" className="clear-button" onClick={clearCart}>Remove all</button>
            </div>
            <button type="button" className="checkout-button" onClick={() => { setBasketOpen(false); setCheckoutOpen(true) }}>CHECKOUT</button>
            <button type="button" className="continue-shopping" onClick={() => setBasketOpen(false)}>Continue shopping</button>
          </>
        )}
      </aside>

      {checkoutOpen ? (
        <div className="checkout-modal-backdrop" onClick={() => setCheckoutOpen(false)}>
          <div className="checkout-modal" onClick={(event) => event.stopPropagation()}>
            <div className="basket-header checkout-header">
              <div className="checkout-brand-heading">
                <PazuriBrand className="checkout-brand" />
                <div>
                  <span className="checkout-eyebrow">SECURE ORDER</span>
                  <h3>Checkout</h3>
                </div>
              </div>
              <button type="button" aria-label="Close checkout" onClick={() => setCheckoutOpen(false)}><X size={18} /></button>
            </div>

            <form onSubmit={handleCheckoutSubmit} className="checkout-form">
              <div className="checkout-layout">
                <div className="checkout-main-column">
                  <section className="checkout-card checkout-shipping-card" aria-label="Shipping information">
                    <div className="checkout-section-title">
                      <span className="checkout-step-number">01</span>
                      <div><h4>Shipping information</h4><p>Tell us how to reach you.</p></div>
                    </div>
                    <div className="checkout-field-grid">
                      <label htmlFor="checkout-full-name">
                        <span>Full Name</span>
                        <input id="checkout-full-name" autoComplete="name" required value={checkoutForm.name} onChange={(event) => { setCheckoutError(''); setCheckoutForm({ ...checkoutForm, name: event.target.value }) }} />
                      </label>
                      <label>
                        <span>Mobile Number</span>
                        <div className="phone-input-wrapper checkout-phone-input-wrapper">
                          <span className="phone-prefix checkout-phone-prefix">🇰🇪 +254</span>
                          <input className="checkout-mobile-number-input" aria-label="Mobile Number" type="tel" inputMode="numeric" autoComplete="tel-national" required value={checkoutForm.phone} onChange={(event) => { setCheckoutError(''); setCheckoutForm({ ...checkoutForm, phone: toKenyanNationalInput(event.target.value) }) }} />
                        </div>
                      </label>
                    </div>
                  </section>

                  <section className="checkout-card checkout-delivery-location" aria-label="Delivery location">
                    <div className="checkout-section-title">
                      <span className="checkout-step-number">02</span>
                      <div><h4>Delivery Location</h4></div>
                    </div>
                    {deliveryLocationsLoading ? (
                      <p role="status">Loading delivery areas…</p>
                    ) : (
                      <>
                        <div className="checkout-destination-picker">
                          <label htmlFor="checkout-landmark-search">Apartment, estate or landmark</label>
                          <div className="searchable-select" ref={deliveryDropdownRef}>
                            <input
                              id="checkout-landmark-search"
                              type="text"
                              role="combobox"
                              aria-autocomplete="list"
                              aria-expanded={destinationListOpen}
                              aria-controls="checkout-destination-options"
                              aria-label="Apartment, Estate or Landmark"
                              autoComplete="street-address"
                              required
                              value={searchTerm}
                              onChange={(event) => {
                                const value = event.target.value
                                const selectedName = selectedDestination?.name.toLowerCase()
                                setSearchTerm(value)
                                if (selectedName && value.toLowerCase().includes(selectedName)) {
                                  setDestinationListOpen(false)
                                } else {
                                  setSelectedDestination(null)
                                  setDeliveryFee(null)
                                  setDestinationListOpen(true)
                                  localStorage.removeItem('pazuri-checkout-destination')
                                  handleDestinationSearch(value)
                                }
                              }}
                              onFocus={() => {
                                setDeliveryDestinations(allDeliveryDestinations)
                                setDestinationListOpen(true)
                              }}
                              onKeyDown={(event) => {
                                if (event.key === 'Escape') setDestinationListOpen(false)
                              }}
                              placeholder="Enter your apartment, estate or landmark"
                            />
                            {destinationListOpen ? <ul className="destination-list" id="checkout-destination-options" role="listbox">
                              {locationSearchLoading && <li className="empty" role="status">Searching destinations…</li>}
                              {locationSearchError && <li className="empty" role="alert">{locationSearchError}</li>}
                              {(deliveryDestinations ?? []).slice(0, 12).map((destination) => {
                                const isSelected = selectedDestination?.id === destination.id
                                return (
                                  <li key={destination.id} className={isSelected ? 'selected' : ''}>
                                    <button
                                      type="button"
                                      role="option"
                                      aria-selected={isSelected}
                                      onClick={() => selectDestination(destination)}
                                    >
                                      <span className="destination-name">{destination.name}</span>
                                    </button>
                                  </li>
                                )
                              })}
                              {locationSuggestions.slice(0, 8).map((suggestion) => (
                                <li key={suggestion.place_id}>
                                  <button
                                    type="button"
                                    role="option"
                                    aria-selected={gpsDestination?.place_id === suggestion.place_id}
                                    onClick={() => selectGpsDestination(suggestion)}
                                  >
                                    <span className="destination-name">{suggestion.display_name}</span>
                                    <small>{suggestion.address_type || 'OpenRoute destination'}</small>
                                  </button>
                                </li>
                              ))}
                              {!locationSearchLoading && (deliveryDestinations ?? []).length === 0 && locationSuggestions.length === 0 && !locationSearchError && (
                                <li className="empty">No matching destinations</li>
                              )}
                            </ul> : null}
                          </div>
                        </div>
                      </>
                    )}
                    <div className="checkout-building-details">
                      <label htmlFor="checkout-building-details">Building / Apartment / House / Location Details</label>
                      <input
                        id="checkout-building-details"
                        type="text"
                        value={buildingLocationDetails}
                        onChange={(event) => {
                          const value = event.target.value
                          setBuildingLocationDetails(value)
                          localStorage.setItem('pazuri-checkout-building-details', value)
                        }}
                        placeholder="Enter your building name, apartment number, estate, floor, house number, or nearby landmark"
                        autoComplete="street-address"
                      />
                    </div>
                  </section>

                  <section className="checkout-card checkout-payment-card" aria-label="Payment">
                    <div className="checkout-section-title">
                      <span className="checkout-step-number">03</span>
                      <div><h4>Payment</h4><p>Payment instructions are confirmed through the existing order process.</p></div>
                    </div>
                    <div className="checkout-payment-option">
                      <span className="checkout-payment-icon"><CreditCard size={19} /></span>
                      <span><strong>Payment method</strong><small>To be confirmed after order placement</small></span>
                      <span className="checkout-payment-state">Existing flow</span>
                    </div>
                  </section>

                  <section className="checkout-card checkout-consent-card" aria-label="Terms and privacy confirmations">
                    <div className="checkout-section-title">
                      <span className="checkout-step-number">04</span>
                      <div><h4>Order confirmation</h4><p>Accept the applicable terms for this order.</p></div>
                    </div>
                    <label className="checkout-consent-option">
                      <input
                        type="checkbox"
                        checked={termsAcknowledged}
                        onChange={(event) => { setCheckoutError(''); setTermsAcknowledged(event.target.checked) }}
                      />
                      <span>I accept the <Link to="/terms-and-conditions">Terms and Conditions</Link> for this order.</span>
                    </label>
                  </section>

                  <section className="checkout-loyalty checkout-card" aria-label="Rewards points">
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
                      </>
                    ) : (
                      <p>
                        {checkoutLoyaltyError || <><Link className="checkout-loyalty-signin" to="/loyalty">Sign in or create a customer account</Link> to use rewards.</>}
                      </p>
                    )}
                    <div className="checkout-prepaid-balance">
                      <h4>Use your prepaid account</h4>
                      {checkoutWalletBalance !== null ? (
                        <>
                          <p>Available balance: <strong>{formatKsh(checkoutWalletBalance)}</strong></p>
                          {checkoutWalletError ? <p className="checkout-error" role="alert">{checkoutWalletError}</p> : null}
                          <label className="checkout-consent-option">
                            <input
                              type="checkbox"
                              checked={usePrepaidBalance}
                              disabled={!checkoutLoyaltyToken || checkoutWalletBalance <= 0 || !checkoutPhoneMatchesLoyalty}
                              onChange={(event) => { setCheckoutError(''); setUsePrepaidBalance(event.target.checked) }}
                            />
                            <span>Apply available prepaid balance to this order.</span>
                          </label>
                          {checkoutForm.phone && !checkoutPhoneMatchesLoyalty && (
                            <p className="checkout-error" role="status">Use the mobile number linked to your customer account to apply prepaid funds.</p>
                          )}
                        </>
                      ) : (
                        <p>{checkoutWalletError || <> <Link className="checkout-loyalty-signin" to="/loyalty">Sign in or create an account</Link> to top up and use your prepaid balance.</>}</p>
                      )}
                    </div>
                  </section>
                </div>

                <aside className="checkout-summary-column" aria-label="Checkout summary">
                  <section className="checkout-card checkout-summary-card" aria-label="Order summary">
                    <div className="checkout-section-title">
                      <span className="checkout-step-number">04</span>
                      <div><h4>Order summary</h4><p>{totalItems} item{totalItems === 1 ? '' : 's'} in your basket</p></div>
                    </div>
                    <div className="checkout-order-items">
                      {cart.map((item) => (
                        <div className="checkout-order-item" key={`${item.id}:${item.variation_id || 0}`}>
                          <StorefrontImage source={item.image_url || item.image} alt="" sizes="48px" loading="eager" />
                          <span className="checkout-order-item-copy">
                            <strong>{item.name}</strong>
                            {item.variation_name ? <small>{item.variation_name}</small> : null}
                            <small>{item.quantity} × <span className="numeric">{formatKsh(getProductPricing(item).price)}</span></small>
                          </span>
                          <strong className="numeric">{formatKsh(getProductPricing(item).price * item.quantity)}</strong>
                        </div>
                      ))}
                    </div>
                    <div className="checkout-summary-lines">
                      <div className="checkout-summary-row"><span>Subtotal</span><strong className="numeric">{formatKsh(subtotal)}</strong></div>
                      <div className="checkout-summary-row checkout-delivery-fee-row"><span>Delivery Fee</span><strong>{selectedDestination && deliveryFee !== null ? formatKsh(deliveryFee) : 'Enter a recognized location'}</strong></div>
                      {loyaltyDiscount > 0 && <div className="checkout-summary-row"><span>Rewards discount</span><strong className="numeric">−{formatKsh(loyaltyDiscount)}</strong></div>}
                      {prepaidApplied > 0 && <div className="checkout-summary-row"><span>Prepaid account applied</span><strong className="numeric">−{formatKsh(prepaidApplied)}</strong></div>}
                      <div className="checkout-summary-row checkout-total-row"><span>Total Amount</span><strong>{selectedDestination && deliveryFee !== null ? formatKsh(payableBeforePrepaid) : 'Enter a recognized location'}</strong></div>
                      {usePrepaidBalance && <div className="checkout-summary-row"><span>Due after prepaid</span><strong className="numeric">{formatKsh(remainingAfterPrepaid)}</strong></div>}
                    </div>
                    {hasDemoCartItems ? <p className="checkout-error" role="alert">Demo items are for presentation only. Remove them before placing an order.</p> : null}
                    {checkoutError ? <p className="checkout-error" role="alert">{checkoutError}</p> : null}
                    <button type="submit" className="primary-button" disabled={checkoutSubmitting || hasDemoCartItems}>{checkoutSubmitting ? 'Placing order…' : 'Place Order'}</button>
                    <p className="checkout-payment-note">Your order total is recalculated by the existing backend before order creation.</p>
                  </section>

                  <section className="checkout-benefits" aria-label="Customer benefits">
                    <h4>Benefits for returning customers</h4>
                    <p>Earn loyalty points on eligible purchases. Your loyalty points and Prepaid Account remain separate.</p>
                    <Link to="/loyalty">Explore customer benefits</Link>
                  </section>
                </aside>
              </div>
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
          orderStatus={paymentSuccess.paymentStatus}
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

  const navItems = [
    { id: 'home', label: 'Home', icon: <Home size={22} /> },
    { id: 'shop', label: 'Shop', icon: <ShoppingBag size={22} /> },
    { id: 'offers', label: 'Offers', icon: <Tag size={22} /> },
    { id: 'deals', label: 'Deals', icon: <Star size={22} /> },
    { id: 'cart', label: 'Cart', icon: <ShoppingCart size={22} strokeWidth={2} />, badge: cartCount > 0 ? cartCount : undefined },
    { id: 'account', label: 'Account', icon: <UserRound size={22} /> },
  ]

  const getActiveId = () => {
    if (pathname === '/' && !hash) return 'home'
    if (pathname.startsWith('/shop') || pathname.startsWith('/products/')) return 'shop'
    if (pathname === '/offers') return 'offers'
    if (pathname === '/deals-of-the-week') return 'deals'
    if (pathname === '/cart') return 'cart'
    if (pathname === '/account' || pathname === '/loyalty') return 'account'
    return 'home'
  }

  const handleNavSelect = (id: string) => {
    switch (id) {
      case 'home':
        navigate('/')
        break
      case 'shop':
        navigate('/shop/raw-fish-butchery')
        break
      case 'cart':
        if (pathname === '/') {
          window.dispatchEvent(new Event('pazuri:open-cart'))
        } else {
          navigate('/', { state: { openCart: true } })
        }
        break
      case 'offers':
        navigate('/offers')
        break
      case 'deals':
        navigate('/deals-of-the-week')
        break
      case 'account':
        navigate('/account')
        break
      case 'rewards':
        navigate('/loyalty')
        break
      case 'blog':
        navigate('/blog')
        break
    }
  }

  return (
    <FloatingMobileNav
      items={navItems}
      activeId={getActiveId()}
      onSelect={handleNavSelect}
    />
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
      navigate('/admin')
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
  const [overview, setOverview] = useState<AdminOverviewReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadOverview = useCallback(async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setOverview(null)
      setError('Administrator session is missing. Sign in again to load Overview.')
      setLoading(false)
      return
    }

    setError('')
    try {
      const response = await adminApi.overview.report(token)
      setOverview(response.overview)
    } catch (loadError) {
      console.error('Unable to load the administrator Overview report.', loadError)
      setOverview(null)
      setError(loadError instanceof Error ? loadError.message : 'Unable to load the Overview report.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadOverview()
    const refreshTimer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void loadOverview()
    }, 30_000)
    return () => window.clearInterval(refreshTimer)
  }, [loadOverview])

  return (
    <div className="section overview-page">
      <div className="page-header">
        <div className="page-header-content">
          <p className="section-kicker">Business performance</p>
          <h1 className="page-title">Overview</h1>
          <p className="page-subtitle">
            {overview
              ? `Reporting activity since ${new Date(overview.baseline_at).toLocaleDateString()}`
              : 'Live reporting from verified business activity'}
          </p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => void loadOverview()} disabled={loading}>
            <RotateCcw size={16} /> {loading ? 'Updating…' : 'Refresh'}
          </button>
        </div>
      </div>

      {error && <p className="overview-error" role="alert">{error}</p>}
      {loading && !overview ? (
        <p className="overview-loading" role="status">Loading reporting data…</p>
      ) : overview && (
        <>
          <div className="overview-metrics-grid">
            <OverviewMetric icon={<DollarSign size={19} />} label="Confirmed revenue" value={formatKsh(Number(overview.confirmed_revenue ?? overview.total_revenue ?? 0))} accent="orange" />
            <OverviewMetric icon={<ShoppingBag size={19} />} label="Total orders" value={overview.total_orders.toLocaleString()} />
            <OverviewMetric icon={<Package size={19} />} label="Products sold" value={overview.total_products_sold.toLocaleString()} />
            <OverviewMetric icon={<Users size={19} />} label="Customers" value={overview.total_customers.toLocaleString()} />
          </div>

          <div className="overview-section">
            <h2>Order status</h2>
            <div className="overview-status-grid">
              <OverviewMetric icon={<Clock size={19} />} label="Pending" value={overview.pending_orders.toLocaleString()} accent="orange" />
              <OverviewMetric icon={<CheckCircle size={19} />} label="Completed orders" value={overview.completed_orders.toLocaleString()} accent="green" />
              <OverviewMetric icon={<ShoppingBag size={19} />} label="Completed sales" value={Number(overview.completed_sales_count ?? overview.completed_orders ?? 0).toLocaleString()} accent="green" />
              <OverviewMetric icon={<Clock size={19} />} label="Partially paid" value={Number(overview.partially_paid_online_orders ?? 0).toLocaleString()} accent="orange" />
              <OverviewMetric icon={<XCircle size={19} />} label="Cancelled" value={overview.cancelled_orders.toLocaleString()} />
              <OverviewMetric icon={<DollarSign size={19} />} label="Average order value" value={formatKsh(overview.average_order_value)} />
            </div>
          </div>

          <div className="overview-section">
            <div className="overview-section-heading">
              <div><h2>Sales performance</h2><p>Confirmed payments and completed sales are tracked separately</p></div>
              <span className="overview-growth">{overview.sales_growth_percent.toFixed(1)}% growth</span>
            </div>
            <div className="overview-revenue-grid">
              <div><span>Today</span><strong>{formatKsh(overview.daily_revenue)}</strong></div>
              <div><span>This week</span><strong>{formatKsh(overview.weekly_revenue)}</strong></div>
              <div><span>This month</span><strong>{formatKsh(overview.monthly_revenue)}</strong></div>
              <div><span>Confirmed revenue</span><strong>{formatKsh(Number(overview.confirmed_revenue ?? overview.total_revenue ?? 0))}</strong></div>
              <div><span>Completed sales value</span><strong>{formatKsh(Number(overview.completed_sales_total ?? overview.total_sales ?? 0))}</strong></div>
            </div>
            <div className="overview-chart" aria-label="Revenue for the last seven days">
              {overview.sales_chart.map((day) => {
                const maxRevenue = Math.max(...overview.sales_chart.map((entry) => entry.revenue), 1)
                const height = day.revenue > 0 ? Math.max((day.revenue / maxRevenue) * 100, 4) : 0
                return (
                  <div className="overview-chart-column" key={day.date}>
                    <span className="overview-chart-amount">{formatKsh(day.revenue)}</span>
                    <div className="overview-chart-track">
                      <div className="overview-chart-bar" style={{ height: `${height}%` }} />
                    </div>
                    <span className="overview-chart-date">{new Date(`${day.date}T00:00:00`).toLocaleDateString(undefined, { weekday: 'short' })}</span>
                  </div>
                )
              })}
            </div>
          </div>

          <div className="overview-lower-grid">
            <section className="overview-section">
              <h2>Top-selling products</h2>
              {overview.top_selling_products.length ? (
                <ol className="overview-products-list">
                  {overview.top_selling_products.map((product) => (
                    <li key={product.product_name}><span>{product.product_name}</span><strong>{product.quantity_sold.toLocaleString()}</strong></li>
                  ))}
                </ol>
              ) : <p className="overview-empty">No verified product sales yet.</p>}
            </section>
            <section className="overview-section">
              <h2>Recent activity</h2>
              {overview.recent_activity.length ? (
                <ul className="overview-activity-list">
                  {overview.recent_activity.map((activity, index) => (
                    <li key={`${activity.order_number}-${activity.created_at}-${index}`}>
                      <strong>{activity.order_number} · {activity.status}</strong>
                      <span>{activity.note || 'Order status updated'}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="overview-empty">No activity since the reporting baseline.</p>}
            </section>
          </div>

          <section className="overview-section">
            <h2>Recent orders</h2>
            {overview.recent_orders.length ? (
              <div className="admin-table-wrap">
                <table className="admin-table overview-orders-table">
                  <thead><tr><th>Order</th><th>Customer</th><th>Total</th><th>Payment</th><th>Status</th><th>Date</th></tr></thead>
                  <tbody>
                    {overview.recent_orders.map((order) => (
                      <tr key={order.order_number}>
                        <td>{order.order_number}</td><td>{order.customer_name}</td>
                        <td>{formatKsh(order.total)}</td><td>{order.payment_status}</td>
                        <td>{order.order_status}</td>
                        <td>{order.created_at ? new Date(order.created_at).toLocaleDateString() : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="overview-empty">No orders since the reporting baseline.</p>}
          </section>
        </>
      )}
    </div>
  )
}

function OverviewMetric({ icon, label, value, accent = 'blue' }: {
  icon: React.ReactNode
  label: string
  value: string
  accent?: 'blue' | 'orange' | 'green'
}) {
  return (
    <div className="overview-metric">
      <span className={`overview-metric-icon ${accent}`}>{icon}</span>
      <span className="overview-metric-label">{label}</span>
      <strong className="overview-metric-value">{value}</strong>
    </div>
  )
}

type ProductManagementForm = {
  name: string
  description: string
  specifications: string
  category: string
  selling_price: string
  discount_price: string
  unit: string
  image_url: string
  stock_quantity: string
  minimum_stock: string
  is_available: boolean
  featured: boolean
  status: string
  sku: string
  specification_options: string[]
  selected_specifications: string[]
  custom_specification: string
}

function ProductsSection() {
  const [products, setProducts] = useState<Product[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [selectedProductIds, setSelectedProductIds] = useState<number[]>([])
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false)
  const [deleteConfirmed, setDeleteConfirmed] = useState(false)
  const [bulkDeleting, setBulkDeleting] = useState(false)
  const [bulkDeleteMessage, setBulkDeleteMessage] = useState('')
  const [selectedCategory, setSelectedCategory] = useState('All Products')
  const [search, setSearch] = useState('')
  const [editing, setEditing] = useState<Product | null>(null)
const [form, setForm] = useState<ProductManagementForm>({
    name: '',
    description: '',
    specifications: '',
    category: APPROVED_PRODUCT_CATEGORIES[0],
    selling_price: '',
    discount_price: '',
    unit: 'kg',
    image_url: '',
    stock_quantity: '0',
    minimum_stock: '0',
    is_available: true,
    featured: false,
    status: 'Active',
    sku: '',
    specification_options: ['Spicy', 'Non-Spicy'] as string[],
    selected_specifications: [] as string[],
    custom_specification: '',
  })
  const [selectedImage, setSelectedImage] = useState<File | null>(null)
  const [selectedImagePreview, setSelectedImagePreview] = useState('')
  const [savingProduct, setSavingProduct] = useState(false)
  const productRequestKey = useRef<string | null>(null)

  useEffect(() => {
    if (!selectedImage) {
      setSelectedImagePreview('')
      return
    }
    const preview = URL.createObjectURL(selectedImage)
    setSelectedImagePreview(preview)
    return () => URL.revokeObjectURL(preview)
  }, [selectedImage])

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) throw new Error('Administrator session is missing.')
    const headers = { Authorization: `Bearer ${token}` }
    const productRes = await fetch(apiUrl('admin/products'), { headers })
    const productPayload = await productRes.json().catch(() => ({}))
    if (!productRes.ok) throw new Error(productPayload.error || 'Unable to load products.')
    setProducts(Array.isArray(productPayload.products) ? productPayload.products : [])
    setError('')
  }

  useEffect(() => {
    load()
      .catch((loadError: unknown) => setError(loadError instanceof Error ? loadError.message : 'Unable to load product data.'))
      .finally(() => setLoading(false))
  }, [])

const reset = () => {
    setEditing(null)
      setSelectedImage(null)
      productRequestKey.current = null
    setForm({
      name: '',
      description: '',
      specifications: '',
      category: APPROVED_PRODUCT_CATEGORIES[0],
      selling_price: '',
      discount_price: '',
      unit: 'kg',
      image_url: '',
      stock_quantity: '0',
      minimum_stock: '0',
      is_available: true,
      featured: false,
      status: 'Active',
      sku: '',
      specification_options: ['Spicy', 'Non-Spicy'] as string[],
      selected_specifications: [] as string[],
      custom_specification: '',
    })
    const token = localStorage.getItem('pazuri-admin-token')
    if (token) {
      void adminApi.products.nextSku(token).then((result) => {
        setForm((current) => ({ ...current, sku: result.sku }))
      }).catch(() => undefined)
    }
}

const handleProductImageUpload = (event: React.ChangeEvent<HTMLInputElement>) => {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  const extension = file.name.split('.').pop()?.toLowerCase()
  const allowedTypes = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp']
  if (!['jpg', 'jpeg', 'png', 'webp'].includes(extension || '') ||
      (file.type !== '' && !allowedTypes.includes(file.type))) {
    setError('Please select a JPG, PNG, or WebP image.')
    return
  }
  if (file.size === 0) {
    setError('The selected image is empty.')
    return
  }
  if (file.size > 5 * 1024 * 1024) {
    setError('Image must be 5 MB or smaller.')
    return
  }
  setError('')
  setSelectedImage(file)
  setForm((current) => ({ ...current, image_url: '' }))
}

const removeProductImage = () => {
  setSelectedImage(null)
  setForm((current) => ({ ...current, image_url: '' }))
}

const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setError('Administrator session is missing.')
      return
    }
    if (!editing && !selectedImage) {
      setError('Please upload a product image before creating the product.')
      return
    }
    setSavingProduct(true)
    const category = form.category
    try {
      const payload: Record<string, unknown> = {
        name: form.name,
        description: form.description,
        selected_specifications: form.selected_specifications,
        category,
        selling_price: Number(form.selling_price),
        discount_price: form.discount_price === '' ? null : Number(form.discount_price),
        unit: form.unit,
        image_url: form.image_url,
        stock_quantity: Number(form.stock_quantity),
        minimum_stock: Number(form.minimum_stock),
        is_available: form.is_available,
        featured: form.featured,
        status: form.status as NonNullable<Product['status']>,
        sku: form.sku,
      }
      if (selectedImage) {
        const formData = new FormData()
        Object.entries(payload).forEach(([key, value]) => {
          if (key === 'image_url') return
          formData.append(key, value == null ? '' : Array.isArray(value) ? JSON.stringify(value) : String(value))
        })
        formData.append('image', selectedImage)
        if (!editing) {
          productRequestKey.current ||= globalThis.crypto?.randomUUID?.()
            || `product-${Date.now()}-${Math.random().toString(16).slice(2)}`
          formData.append('idempotency_key', productRequestKey.current)
        }
        const result = editing
          ? await adminApi.products.update(token, editing.id, formData)
          : await adminApi.products.create(token, formData)
        if (!result.product?.image_url) throw new Error('The server did not save the product image.')
      } else if (editing) {
        const result = await adminApi.products.update(token, editing.id, payload)
        if (!result.product) throw new Error('The server did not return the saved product.')
      } else {
        throw new Error('Please upload a product image before creating the product.')
      }
      reset()
      await load()
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : 'Unable to save product.')
    } finally {
      setSavingProduct(false)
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
      await adminApi.products.delete(token, productId)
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
    .filter((product) => selectedCategory === 'All Products' || normalizeCategoryName(product.category) === selectedCategory)
    .filter((product) => `${product.name} ${product.description}`.toLowerCase().includes(search.toLowerCase()))
  const filteredIds = filteredProducts.map((product) => product.id)
  const allFilteredSelected = filteredIds.length > 0 && filteredIds.every((id) => selectedProductIds.includes(id))

  const toggleProductSelection = (productId: number) => {
    setSelectedProductIds((current) => current.includes(productId)
      ? current.filter((id) => id !== productId)
      : [...current, productId])
  }

  const toggleSelectAllVisible = () => {
    setSelectedProductIds((current) => allFilteredSelected
      ? current.filter((id) => !filteredIds.includes(id))
      : Array.from(new Set([...current, ...filteredIds])))
  }

  const closeDeleteDialog = () => {
    if (bulkDeleting) return
    setDeleteDialogOpen(false)
    setDeleteConfirmed(false)
  }

  const deleteSelectedProducts = async () => {
    if (bulkDeleting || !deleteConfirmed || selectedProductIds.length === 0) return
    setBulkDeleting(true)
    setBulkDeleteMessage('')
    setError('')
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setError('Administrator session is missing.')
      setBulkDeleting(false)
      return
    }
    const requestedIds = Array.from(new Set(selectedProductIds))
    const deletedIds = new Set<number>()
    const alreadyAbsentIds = new Set<number>()
    const resolvedIds = new Set<number>()
    try {
      for (const batch of chunkProductIds(requestedIds)) {
        const result = await adminApi.products.bulkDelete(token, batch, 'DELETE PRODUCTS PERMANENTLY')
        const confirmedBatchIds = new Set(result.deleted_ids.filter((id) => batch.includes(id)))
        if (confirmedBatchIds.size !== result.deleted_ids.length) {
          throw new Error('The server returned duplicate or unexpected product IDs. This batch was not accepted as complete.')
        }
        confirmedBatchIds.forEach((id) => deletedIds.add(id))
        confirmedBatchIds.forEach((id) => resolvedIds.add(id))

        const reportedSkipped = new Set((result.skipped_ids || []).filter((id) => batch.includes(id)))
        const reportedFailures = result.failed || []
        const confirmedAbsentIds = new Set(
          [...reportedSkipped].filter((id) =>
            reportedFailures.some((failure) => failure.id === id && failure.reason === 'Product does not exist.'),
          ),
        )
        confirmedAbsentIds.forEach((id) => alreadyAbsentIds.add(id))
        confirmedAbsentIds.forEach((id) => resolvedIds.add(id))

        const unconfirmedIds = batch.filter((id) => !resolvedIds.has(id))
        const unexplainedFailures = reportedFailures.filter((failure) =>
          batch.includes(failure.id) && !confirmedAbsentIds.has(failure.id),
        )
        if (unconfirmedIds.length > 0 || unexplainedFailures.length > 0 || reportedFailures.some((failure) => !batch.includes(failure.id))) {
          const remainingIds = requestedIds.filter((id) => !resolvedIds.has(id))
          setSelectedProductIds(remainingIds)
          setBulkDeleteMessage(
            `${deletedIds.size} product${deletedIds.size === 1 ? '' : 's'} deleted; ${alreadyAbsentIds.size} already absent; ${remainingIds.length} remain selected.`,
          )
          throw new Error(
            unexplainedFailures[0]?.reason
              || 'The server did not confirm every selected product as deleted or already absent. The remaining selection is preserved.',
          )
        }
        if (result.deleted_count !== confirmedBatchIds.size || result.deleted_ids.length !== confirmedBatchIds.size) {
          const remainingIds = requestedIds.filter((id) => !resolvedIds.has(id))
          setSelectedProductIds(remainingIds)
          throw new Error('The server returned an inconsistent deletion result. Products not confirmed as deleted remain selected.')
        }
      }
      if (resolvedIds.size !== requestedIds.length) {
        const remainingIds = requestedIds.filter((id) => !resolvedIds.has(id))
        setSelectedProductIds(remainingIds)
        throw new Error('Some products were not confirmed as deleted. The remaining selection is preserved.')
      }
      setSelectedProductIds([])
      setDeleteDialogOpen(false)
      setDeleteConfirmed(false)
      setBulkDeleteMessage(
        `${deletedIds.size} product${deletedIds.size === 1 ? '' : 's'} permanently deleted${alreadyAbsentIds.size ? `; ${alreadyAbsentIds.size} already absent` : ''}.`,
      )
      await load()
    } catch (deleteError) {
      setDeleteDialogOpen(false)
      setDeleteConfirmed(false)
      setSelectedProductIds(requestedIds.filter((id) => !resolvedIds.has(id)))
      if (resolvedIds.size > 0 && !requestedIds.every((id) => resolvedIds.has(id))) {
        const remainingCount = requestedIds.length - resolvedIds.size
        setBulkDeleteMessage(
          `${deletedIds.size} product${deletedIds.size === 1 ? '' : 's'} deleted; ${alreadyAbsentIds.size} already absent; ${remainingCount} remain selected.`,
        )
      }
      setError(deleteError instanceof Error ? deleteError.message : 'Unable to delete selected products.')
    } finally {
      setBulkDeleting(false)
    }
  }

  return (
    <div className="section">
      <div className="page-header">
        <div className="page-header-content">
          <p className="section-kicker">Products</p>
          <h1 className="page-title">Product Management</h1>
          <p className="page-subtitle">Manage your product catalog, inventory, and pricing</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-primary" onClick={reset}>
            <Plus size={18} />
            Add Product
          </button>
        </div>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      {bulkDeleteMessage && <p className="text-success" role="status">{bulkDeleteMessage}</p>}
      {loading && <p role="status">Loading products…</p>}

      {selectedProductIds.length > 0 && (
        <div className="admin-bulk-toolbar" role="toolbar" aria-label="Selected product actions">
          <span>{selectedProductIds.length} product{selectedProductIds.length === 1 ? '' : 's'} selected</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSelectedProductIds([])}>Clear Selection</button>
          <button
            type="button"
            className="btn btn-error btn-sm"
            disabled={bulkDeleting}
            onClick={() => {
              setDeleteConfirmed(false)
              setDeleteDialogOpen(true)
            }}
          >
            Delete
          </button>
        </div>
      )}

      <div className="dashboard-card" style={{ marginBottom: 'var(--space-6)' }}>
        <div className="flex flex-wrap gap-4 items-center" style={{ padding: 'var(--space-5) var(--space-6)', borderBottom: '1px solid var(--color-border-light)' }}>
          <h3 className="text-lg font-medium">Product Categories</h3>
          <div className="shop-category-nav" role="tablist" aria-label="Product categories" style={{ flex: 1 }}>
            {['All Products', ...APPROVED_PRODUCT_CATEGORIES].map((categoryName) => (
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
            <label className="form-label" htmlFor="product-category">Category *</label>
            <select id="product-category" className="form-select form-input-md" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
              {APPROVED_PRODUCT_CATEGORIES.map((categoryName) => <option key={categoryName} value={categoryName}>{categoryName}</option>)}
            </select>
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Description *</label>
            <textarea rows={3} className="form-textarea" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} required />
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Specifications</label>
            <div className="product-specification-options">
              {form.specification_options.map((specification) => (
                <label className="product-specification-option" key={specification}>
                  <input
                    type="checkbox"
                    checked={form.selected_specifications.includes(specification)}
                    onChange={(event) => setForm((current) => ({
                      ...current,
                      selected_specifications: event.target.checked
                        ? [...current.selected_specifications, specification]
                        : current.selected_specifications.filter((item) => item !== specification),
                    }))}
                  />
                  <span>{specification}</span>
                  <button
                    type="button"
                    className="product-specification-remove"
                    aria-label={`Remove ${specification}`}
                    onClick={() => setForm((current) => ({
                      ...current,
                      specification_options: current.specification_options.filter((item) => item !== specification),
                      selected_specifications: current.selected_specifications.filter((item) => item !== specification),
                    }))}
                  >
                    ×
                  </button>
                </label>
              ))}
            </div>
            <div className="product-specification-add">
              <input
                type="text"
                className="form-input form-input-md"
                value={form.custom_specification}
                placeholder="Add a specification"
                onChange={(event) => setForm((current) => ({ ...current, custom_specification: event.target.value }))}
              />
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  const value = form.custom_specification.trim()
                  if (!value) return
                  setForm((current) => ({
                    ...current,
                    specification_options: current.specification_options.includes(value)
                      ? current.specification_options
                      : [...current.specification_options, value],
                    selected_specifications: current.selected_specifications.includes(value)
                      ? current.selected_specifications
                      : [...current.selected_specifications, value],
                    custom_specification: '',
                  }))
                }}
              >
                Add
              </button>
            </div>
          </div>
          <div className="form-group">
            <label className="form-label">SKU</label>
            <input type="text" className="form-input form-input-md" value={form.sku} readOnly={!editing} />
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
            <select className="form-select form-input-md" value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} required>
              <option value="kg">Kilograms (kg)</option>
              <option value="pcs">Pieces (pcs)</option>
              <option value="ml">Milliliters (ml)</option>
            </select>
          </div>
          <div className="form-group md:col-span-2">
            <label className="form-label">Product Image *</label>
            <div className="flex gap-3 flex-wrap items-center">
              {(selectedImagePreview || form.image_url) && (
                <div className="relative">
                  <img src={selectedImagePreview || localImage(form.image_url)} alt="Product image preview" className="h-24 w-24 object-cover rounded-lg border border-color-border" />
                  <button type="button" className="absolute top-1 right-1 btn btn-error btn-xs" aria-label="Remove image" onClick={removeProductImage} title="Remove image">×</button>
                </div>
              )}
              <label className="btn btn-secondary">
                <Upload size={18} />
                {selectedImagePreview || form.image_url ? 'Change Image' : 'Upload Image'}
                <input type="file" accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" className="sr-only" onChange={handleProductImageUpload} disabled={savingProduct} />
              </label>
              {savingProduct && (
                <div className="flex flex-col gap-1" role="status" aria-live="polite">
                  <progress aria-label="Uploading product image" />
                  <span className="text-xs text-tertiary">{selectedImage ? 'Uploading image and saving product…' : 'Saving product…'}</span>
                </div>
              )}
            </div>
            <p className="form-hint">JPG, PNG, or WebP up to 5 MB. The image uploads when you save the product.</p>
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
<div className="form-group md:col-span-2 flex justify-end gap-3 pt-4 border-t">
            {editing && <button type="button" className="btn btn-secondary" onClick={reset}>Cancel</button>}
            <button type="submit" className="btn btn-primary" disabled={savingProduct}>{savingProduct ? 'Saving…' : editing ? 'Save Product' : 'Create Product'}</button>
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
                  <th className="table-th">
                    <input
                      type="checkbox"
                      aria-label="Select all visible products"
                      checked={allFilteredSelected}
                      onChange={toggleSelectAllVisible}
                    />
                  </th>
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
                      <input
                        type="checkbox"
                        aria-label={`Select ${product.name}`}
                        checked={selectedProductIds.includes(product.id)}
                        onChange={() => toggleProductSelection(product.id)}
                      />
                    </td>
                    <td className="table-td">
                      <img src={localImage(product.image_url || product.image)} alt="" width="60" height="60" className="rounded-lg object-cover" />
                    </td>
                    <td className="table-td"><span className="font-medium">{product.name}</span></td>
                    <td className="table-td"><span className="badge badge-primary">{product.category}</span></td>
                    <td className="table-td numeric">{formatKsh(Number(product.selling_price || product.price || 0))}</td>
                    <td className="table-td">
                      <span className={Number(product.stock_quantity ?? 0) <= (product.minimum_stock || 0) && product.is_available ? 'text-warning font-medium' : ''}>
                        {product.stock_quantity ?? 0}
                        {Number(product.stock_quantity ?? 0) <= (product.minimum_stock || 0) && product.is_available && <span className="badge badge-warning ml-1">Low</span>}
                      </span>
                    </td>
                    <td className="table-td">
                      <span className={`badge ${product.is_available ? 'badge-success' : 'badge-neutral'}`}>{product.status}</span>
                    </td>
                    <td className="table-td">
                      <div className="table-actions">
                        <button className="table-action-btn" onClick={() => {
                          setSelectedImage(null)
                          productRequestKey.current = null
                          setEditing(product)
                          const selectedSpecifications = product.serving_sizes?.length
                            ? product.serving_sizes
                            : (product.specifications ? product.specifications.split(',').map((item) => item.trim()).filter(Boolean) : [])
                          const normalizedUnit = ({ 'per kg': 'kg', kilograms: 'kg', kilogram: 'kg', pieces: 'pcs', piece: 'pcs', milliliters: 'ml', milliliter: 'ml' } as Record<string, string>)[String(product.unit || '').toLowerCase()]
                            || (['kg', 'pcs', 'ml'].includes(String(product.unit || '').toLowerCase()) ? String(product.unit).toLowerCase() : 'pcs')
                          setForm({
                            name: product.name,
                            description: product.description,
                            specifications: product.specifications || '',
                            category: normalizeCategoryName(product.category),
                            selling_price: String(product.selling_price || product.price || 0),
                            discount_price: product.discount_price == null ? '' : String(product.discount_price),
                            unit: normalizedUnit,
                            image_url: product.image_url || '',
                            stock_quantity: String(product.stock_quantity || 0),
                            minimum_stock: String(product.minimum_stock || 0),
                            is_available: product.is_available !== false,
                            featured: product.featured === true,
                            status: product.status || 'Active',
                            sku: product.sku || '',
                            specification_options: Array.from(new Set(['Spicy', 'Non-Spicy', ...selectedSpecifications])),
                            selected_specifications: selectedSpecifications,
                            custom_specification: '',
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
      {deleteDialogOpen && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="bulk-delete-title" onClick={closeDeleteDialog}>
          <div className="modal max-w-md" role="alertdialog" onClick={(event) => event.stopPropagation()}>
            <div className="modal-header">
              <h3 id="bulk-delete-title" className="modal-title">Delete {selectedProductIds.length} selected products?</h3>
            </div>
            <div className="modal-body">
              <p className="modal-message">This permanently removes the selected products and queues associated media cleanup.</p>
              <label className="flex items-center gap-2" style={{ marginTop: '16px' }}>
                <input
                  type="checkbox"
                  aria-label="I confirm I want to permanently delete these products"
                  checked={deleteConfirmed}
                  onChange={(event) => setDeleteConfirmed(event.target.checked)}
                />
                I confirm I want to permanently delete these products
              </label>
              <div className="flex justify-end gap-3" style={{ marginTop: '20px' }}>
                <button type="button" className="btn btn-secondary" onClick={closeDeleteDialog} disabled={bulkDeleting}>Cancel</button>
                <button
                  type="button"
                  className="btn btn-error admin-bulk-action-confirm"
                  disabled={!deleteConfirmed || bulkDeleting}
                  onClick={() => void deleteSelectedProducts()}
                >
                  {bulkDeleting ? 'Deleting…' : 'Delete'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function OrdersSection() {
  const [orders, setOrders] = useState<any[]>([])
  const [status, setStatus] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [paymentOrder, setPaymentOrder] = useState<any | null>(null)
  const [paymentSubmitting, setPaymentSubmitting] = useState(false)
  const [paymentError, setPaymentError] = useState('')
  const [paymentForm, setPaymentForm] = useState({
    payment_method: 'M-Pesa',
    payment_reference: '',
    amount: '',
    note: '',
    confirm_receipt: false,
  })
  const [lastOrderId, setLastOrderId] = useState<number | null>(null)
  const [polling, setPolling] = useState(true)

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return
    setLoading(true)
    setError('')
    try {
      const res = await fetch(apiUrl('orders'), { headers: { Authorization: `Bearer ${token}` } })
      const payload = await res.json()
      if (!res.ok) throw new Error(payload.error || 'Unable to load orders.')
      const loadedOrders = Array.isArray(payload.orders) ? payload.orders : []
      setOrders(loadedOrders)
      if (loadedOrders.length > 0) {
        const maxId = Math.max(...loadedOrders.map((o: any) => o.id))
        setLastOrderId(maxId)
      }
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : 'Unable to load orders.')
    } finally {
      setLoading(false)
    }
  }

  // Poll for new orders in real-time
  useEffect(() => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return

    let intervalId: ReturnType<typeof setInterval>
    let isActive = true

    const checkForNewOrders = async () => {
      if (!isActive || !polling) return
      try {
        const response = await fetch(apiUrl(`orders/latest?after_id=${lastOrderId ?? 0}`), {
          headers: { Authorization: `Bearer ${token}` },
        })
        if (response.ok) {
          const data = await response.json()
          if (data.newOrdersCount > 0 && data.latestOrderId) {
            // New orders detected, reload the full list
            await load()
          }
        }
      } catch (pollError) {
        console.warn('Order polling failed:', pollError)
      }
    }

    // Initial load
    load()

    // Start polling every 10 seconds
    intervalId = setInterval(checkForNewOrders, 10000)

    return () => {
      isActive = false
      if (intervalId) clearInterval(intervalId)
    }
  }, [lastOrderId, polling])

  const updateStatus = async (orderId: number, nextStatus: string) => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return setError('Administrator session is missing.')
    setError('')
    try {
      const response = await fetch(apiUrl(`admin/orders/${orderId}/status`), {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: nextStatus }),
      })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload.error || 'Unable to update order status.')
      await load()
    } catch (updateError) {
      setError(updateError instanceof Error ? updateError.message : 'Unable to update order status.')
    }
  }

  const statusOptions = ['PENDING_CONFIRMATION', 'ACCEPTED', 'PROCESSING', 'PREPARING', 'READY', 'DISPATCHED', 'OUT_FOR_DELIVERY', 'DELIVERED', 'COMPLETED', 'CANCELLED']
  const visible = status ? orders.filter((order) => order.order_status === status) : orders
  const startPaymentVerification = (order: any) => {
    setPaymentOrder(order)
    setPaymentError('')
    setPaymentForm({
      payment_method: 'M-Pesa',
      payment_reference: '',
      amount: String(order.amount_due ?? order.total ?? ''),
      note: '',
      confirm_receipt: false,
    })
  }
  const submitPaymentVerification = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!paymentOrder || paymentSubmitting) return
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return setPaymentError('Administrator session is missing.')
    setPaymentSubmitting(true)
    setPaymentError('')
    try {
      const response = await fetch(apiUrl(`admin/orders/${paymentOrder.id}/payments/verify`), {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(paymentForm),
      })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload.error || 'Unable to verify payment.')
      setPaymentOrder(null)
      await load()
    } catch (submitError) {
      setPaymentError(submitError instanceof Error ? submitError.message : 'Unable to verify payment.')
    } finally {
      setPaymentSubmitting(false)
    }
  }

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
          <button
            type="button"
            className={`btn btn-sm ${polling ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setPolling(!polling)}
            aria-label={polling ? 'Pause real-time polling' : 'Resume real-time polling'}
          >
            {polling ? (
              <>
                <Radio size={16} aria-hidden="true" />
                <span>Live</span>
              </>
            ) : (
              <>
                <Pause size={16} aria-hidden="true" />
                <span>Paused</span>
              </>
            )}
          </button>
        </div>
      </div>

      {error ? <p className="overview-error" role="alert">{error}</p> : null}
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
                  <th className="table-th">Building / Location Details</th>
                  <th className="table-th">Total</th>
                  <th className="table-th">Payment</th>
                  <th className="table-th">Status</th>
                  <th className="table-th">Payment approval</th>
                  <th className="table-th">Action</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((order) => (
                  <tr key={order.id} className="table-row table-row-hover">
                    <td className="table-td"><code className="text-sm">{order.order_number}</code></td>
                    <td className="table-td"><span className="font-medium">{order.customer_name}</span></td>
                    <td className="table-td phone-number">{formatKenyanPhone(order.customer_phone)}</td>
                    <td className="table-td">
                      <strong>{order.building_location_details || '—'}</strong>
                      {order.additional_location_details ? <small className="block">{order.additional_location_details}</small> : null}
                    </td>
                    <td className="table-td numeric"><strong>{formatKsh(Number(order.total || 0))}</strong></td>
                    <td className="table-td">
                      <span className={`badge ${order.payment_status === 'PAID' ? 'badge-success' : 'badge-warning'}`}>
                        {order.payment_status}
                      </span>
                      <small className="order-payment-balance">Paid {formatKsh(Number(order.amount_paid || 0))} · Due {formatKsh(Number(order.amount_due ?? order.total ?? 0))}</small>
                    </td>
                    <td className="table-td">
                      <select
                        className="form-select form-input-sm"
                        value={order.order_status}
                        onChange={(e) => void updateStatus(order.id, e.target.value)}
                      >
                        {statusOptions.map((item) => <option key={item} value={item}>{item}</option>)}
                      </select>
                      <details className="order-status-history">
                        <summary>History ({order.status_history?.length || 0})</summary>
                        <ul>
                          {(order.status_history || []).map((update: any) => (
                            <li key={update.id}>
                              <strong>{update.status}</strong> · {update.updated_by || 'System'} · {update.created_at ? new Date(update.created_at).toLocaleString() : 'Time unavailable'}
                              {update.note ? <span>{update.note}</span> : null}
                            </li>
                          ))}
                        </ul>
                      </details>
                    </td>
                    <td className="table-td">
                      {Number(order.amount_due ?? order.total ?? 0) > 0 && order.order_status !== 'CANCELLED' ? (
                        <button className="btn btn-secondary btn-sm" onClick={() => startPaymentVerification(order)}>Verify payment</button>
                      ) : (
                        <span className="badge badge-success">Fully paid</span>
                      )}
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
      {paymentOrder ? (
        <div className="admin-payment-modal-backdrop" onClick={() => setPaymentOrder(null)}>
          <section className="admin-payment-modal" role="dialog" aria-modal="true" aria-labelledby="admin-payment-title" onClick={(event) => event.stopPropagation()}>
            <h2 id="admin-payment-title">Verify payment · {paymentOrder.order_number}</h2>
            <p>Remaining balance: <strong>{formatKsh(Number(paymentOrder.amount_due ?? paymentOrder.total ?? 0))}</strong></p>
            <p className="admin-payment-warning">Only approve funds you have confirmed as received. For M-Pesa, match the reference against the official M-Pesa transaction statement; this project has no automated M-Pesa callback.</p>
            {(paymentOrder.payment_history || []).map((payment: any) => (
              <p className="admin-payment-history" key={payment.id}>
                {payment.payment_method} · {formatKsh(Number(payment.amount))} · {payment.payment_reference || 'No reference'}
              </p>
            ))}
            <form onSubmit={submitPaymentVerification}>
              <label className="form-label">Payment method
                <select className="form-select form-input-md" value={paymentForm.payment_method} onChange={(event) => setPaymentForm({ ...paymentForm, payment_method: event.target.value })}>
                  <option value="M-Pesa">M-Pesa</option>
                  <option value="Cash">Cash</option>
                  <option value="Card">Card</option>
                </select>
              </label>
              <label className="form-label">Amount received (KSh)
                <input className="form-input form-input-md" type="number" min="0.01" step="0.01" max={Number(paymentOrder.amount_due ?? paymentOrder.total ?? 0)} required value={paymentForm.amount} onChange={(event) => setPaymentForm({ ...paymentForm, amount: event.target.value })} />
              </label>
              <label className="form-label">Transaction reference {paymentForm.payment_method === 'M-Pesa' ? '*' : ''}
                <input className="form-input form-input-md" type="text" required={paymentForm.payment_method === 'M-Pesa'} value={paymentForm.payment_reference} onChange={(event) => setPaymentForm({ ...paymentForm, payment_reference: event.target.value })} />
              </label>
              <label className="form-label">Verification note
                <textarea className="form-textarea" rows={2} maxLength={500} value={paymentForm.note} onChange={(event) => setPaymentForm({ ...paymentForm, note: event.target.value })} />
              </label>
              <label className="admin-payment-confirm">
                <input type="checkbox" required checked={paymentForm.confirm_receipt} onChange={(event) => setPaymentForm({ ...paymentForm, confirm_receipt: event.target.checked })} />
                <span>I confirm this payment has been received and verified.</span>
              </label>
              {paymentError ? <p className="checkout-error" role="alert">{paymentError}</p> : null}
              <div className="admin-payment-actions">
                <button type="button" className="btn btn-secondary" onClick={() => setPaymentOrder(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary" disabled={paymentSubmitting}>{paymentSubmitting ? 'Saving…' : 'Confirm payment'}</button>
              </div>
            </form>
          </section>
        </div>
      ) : null}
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
    if (!token) {
      window.alert('Administrator session is missing.')
      return
    }
    try {
      try {
        await adminApi.categories.delete(token, categoryId)
      } catch (deleteError) {
        if (!(deleteError instanceof ApiError) || deleteError.status !== 409) throw deleteError
        const payload = deleteError.payload
        const productCount = payload && typeof payload === 'object' && 'product_count' in payload
          ? Number(payload.product_count)
          : 0
        const reassignment = window.prompt(
          `This category contains ${productCount || 'some'} products. Enter a target category ID to reassign and delete:`,
        )
        if (reassignment === null || !reassignment.trim()) return
        const targetId = Number(reassignment)
        if (!Number.isInteger(targetId) || targetId <= 0) {
          window.alert('Enter a valid target category ID.')
          return
        }
        await adminApi.categories.delete(token, categoryId, { reassign_to: targetId })
      }
      await load()
    } catch (deleteError) {
      window.alert(deleteError instanceof Error ? deleteError.message : 'Unable to delete category.')
    }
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
                        <button className="table-action-btn delete" aria-label={`Delete ${category.name}`} onClick={() => void remove(category.id)}>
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
  const [offersLoading, setOffersLoading] = useState(true)
  const [offersError, setOffersError] = useState('')
  const [productsError, setProductsError] = useState('')
  const [selectedOfferIds, setSelectedOfferIds] = useState<number[]>([])
  const [bulkDeleting, setBulkDeleting] = useState(false)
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
    display_location: 'offers',
    is_published: true,
  })

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setOffers([])
      setOffersError('Administrator session is missing. Sign in again to load promotions.')
      setOffersLoading(false)
      return
    }

    setOffersLoading(true)
    try {
      const offerPayload = await adminApi.offers.list(token)
      setOffers(Array.isArray(offerPayload.offers) ? offerPayload.offers : [])
      setSelectedOfferIds([])
      setOffersError('')
      try {
        const productPayload = await publicApi.products.list()
        setProducts(Array.isArray(productPayload.products) ? productPayload.products : [])
        setProductsError('')
      } catch (loadError) {
        setProducts([])
        setProductsError(loadError instanceof Error ? loadError.message : 'Unable to load product names.')
      }
    } catch (loadError) {
      setOffers([])
      setSelectedOfferIds([])
      setOffersError(loadError instanceof Error ? loadError.message : 'Unable to load promotions from the server.')
    } finally {
      setOffersLoading(false)
    }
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
      display_location: 'offers',
      is_published: true,
    })
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setOffersError('Administrator session is missing. Sign in again before saving a promotion.')
      return
    }
    const payload = {
      ...form,
      product_id: form.product_id ? Number(form.product_id) : undefined,
      promo_price: Number(form.promo_price || 0),
      original_price: Number(form.original_price || 0),
      display_location: form.display_location as 'deals' | 'offers' | undefined,
    }
    try {
      if (editing) await adminApi.offers.update(token, editing.id, payload)
      else await adminApi.offers.create(token, payload)
      reset()
      await load()
    } catch (saveError) {
      setOffersError(saveError instanceof Error ? saveError.message : 'Unable to save promotion.')
    }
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
      display_location: offer.display_location || 'offers',
      is_published: offer.is_published !== false,
    })
  }

  const remove = async (offerId: number) => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      window.alert('Administrator session is missing.')
      return
    }
    try {
      await adminApi.offers.delete(token, offerId)
      await load()
    } catch (deleteError) {
      setOffersError(deleteError instanceof Error ? deleteError.message : 'Unable to delete offer.')
    }
  }

  const removeSelected = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setOffersError('Administrator session is missing.')
      return
    }
    if (!selectedOfferIds.length || !window.confirm(`Delete ${selectedOfferIds.length} selected campaign${selectedOfferIds.length === 1 ? '' : 's'}?`)) return

    setBulkDeleting(true)
    setOffersError('')
    try {
      const selectedIds = [...selectedOfferIds]
      const results = await Promise.allSettled(selectedIds.map((id) => adminApi.offers.delete(token, id)))
      const failedIds = selectedIds.filter((_, index) => results[index].status === 'rejected')
      await load()
      setSelectedOfferIds(failedIds)
      if (failedIds.length) {
        setOffersError(`${selectedIds.length - failedIds.length} campaign(s) deleted; ${failedIds.length} could not be deleted. Retry the selected campaigns.`)
      }
    } finally {
      setBulkDeleting(false)
    }
  }

  const getDiscountPercent = (offer: Offer) => {
    const original = Number(offer.original_price || 0)
    const promo = Number(offer.promo_price || 0)
    if (original > 0 && promo > 0 && promo < original) {
      return Math.round((1 - promo / original) * 100)
    }
    return 0
  }

  return (
    <div className="section offers-admin-neu">
      <div className="page-header">
        <div>
          <p className="section-kicker">Offers</p>
          <h1 className="page-title">Promotion Management</h1>
          <p className="page-subtitle">Create and manage promotional offers for customers</p>
        </div>
      </div>

      <div className="admin-neu-card mb-6">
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
            <label className="form-label">Display Location</label>
            <select className="form-select form-input-md" value={form.display_location} onChange={(e) => setForm({ ...form, display_location: e.target.value })}>
              <option value="offers">Offers</option>
              <option value="deals">Deals of the Week</option>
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

      <div className="admin-neu-card">
        <div className="flex items-center justify-between gap-3 mb-4">
          <h3 className="text-lg font-medium">Campaigns</h3>
          <button type="button" className="btn btn-error" disabled={selectedOfferIds.length === 0 || bulkDeleting} onClick={() => void removeSelected()}>
            {bulkDeleting ? 'Deleting…' : `Delete selected (${selectedOfferIds.length})`}
          </button>
        </div>
        {offersError ? <p className="form-error" role="alert">{offersError}</p> : null}
        {productsError ? <p className="form-error" role="alert">{productsError}</p> : null}
        {offersLoading ? <p role="status">Loading promotions…</p> : offers.length === 0 ? (
          !offersError ? (
            <div className="empty-state">
              <Tag size={32} />
              <p className="text-tertiary">No promotions have been created.</p>
            </div>
          ) : null
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr className="table-header">
                  <th className="table-th">
                    <input
                      type="checkbox"
                      aria-label="Select all campaigns"
                      checked={offers.length > 0 && selectedOfferIds.length === offers.length}
                      onChange={(event) => setSelectedOfferIds(event.target.checked ? offers.map((offer) => offer.id) : [])}
                    />
                  </th>
                  <th className="table-th">Image</th>
                  <th className="table-th">Title</th>
                  <th className="table-th">Badge</th>
                  <th className="table-th">Linked Product</th>
                  <th className="table-th">Promo Price</th>
                  <th className="table-th">Original Price</th>
                  <th className="table-th">Discount</th>
                  <th className="table-th">Status</th>
                  <th className="table-th">Display Location</th>
                  <th className="table-th">Validity</th>
                  <th className="table-th">Actions</th>
                </tr>
              </thead>
              <tbody>
                {offers.map((offer) => (
                  <tr key={offer.id} className="table-row table-row-hover">
                    <td className="table-td">
                      <input
                        type="checkbox"
                        aria-label={`Select campaign ${offer.title}`}
                        checked={selectedOfferIds.includes(offer.id)}
                        onChange={(event) => setSelectedOfferIds((current) => event.target.checked
                          ? [...current, offer.id]
                          : current.filter((id) => id !== offer.id))}
                      />
                    </td>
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
                      {getDiscountPercent(offer) > 0 ? (
                        <span className="badge badge-primary">{getDiscountPercent(offer)}% OFF</span>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="table-td">
                      <span className={`badge ${offer.is_published ? 'badge-success' : 'badge-neutral'}`}>
                        {offer.is_published ? 'Published' : 'Deactivated'}
                      </span>
                    </td>
                    <td className="table-td">{offer.display_location === 'deals' ? 'Deals of the Week' : 'Offers'}</td>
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
  const [deals, setDeals] = useState<Deal[]>([])
  const [products, setProducts] = useState<Product[]>([])
  const [editing, setEditing] = useState<number | null>(null)
  const [dealsError, setDealsError] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [selectedDealIds, setSelectedDealIds] = useState<number[]>([])
  const [bulkDeleting, setBulkDeleting] = useState(false)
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
    display_location: 'deals',
  })

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setDeals([])
      setDealsError('Administrator session is missing. Sign in again to load deals.')
      setLoading(false)
      return
    }

    setLoading(true)
    try {
      const [dealPayload, productPayload] = await Promise.all([
        adminApi.deals.adminList(token),
        adminApi.products.list(token),
      ])
      setDeals(Array.isArray(dealPayload.deals) ? dealPayload.deals : [])
      setProducts(Array.isArray(productPayload.products) ? productPayload.products : [])
      setSelectedDealIds([])
      setDealsError('')
    } catch (loadError) {
      setDeals([])
      setDealsError(loadError instanceof Error ? loadError.message : 'Unable to load deals from the server.')
    } finally {
      setLoading(false)
    }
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
      display_location: 'deals',
    })
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setDealsError('Administrator session is missing. Sign in again before saving a deal.')
      return
    }
    const payload = {
      ...form,
      original_price: Number(form.original_price || 0),
      deal_price: Number(form.deal_price || 0),
      display_order: Number(form.display_order || 0),
      product_ids: form.product_ids,
      display_location: form.display_location as Deal['display_location'],
    }
    setSaving(true)
    setDealsError('')
    try {
      if (editing) await adminApi.deals.update(token, editing, payload)
      else await adminApi.deals.create(token, payload)
      reset()
      await load()
    } catch (saveError) {
      setDealsError(saveError instanceof Error ? saveError.message : 'Unable to save deal.')
    } finally {
      setSaving(false)
    }
  }

  const remove = async (dealId: number) => {
    if (!window.confirm('Delete this deal?')) return
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      window.alert('Administrator session is missing.')
      return
    }
    try {
      await adminApi.deals.delete(token, dealId)
      await load()
    } catch (deleteError) {
      window.alert(deleteError instanceof Error ? deleteError.message : 'Unable to delete deal.')
    }
  }

  const removeSelected = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setDealsError('Administrator session is missing.')
      return
    }
    if (!selectedDealIds.length || !window.confirm(`Delete ${selectedDealIds.length} selected deal${selectedDealIds.length === 1 ? '' : 's'}?`)) return

    setBulkDeleting(true)
    setDealsError('')
    try {
      const results = await Promise.allSettled(selectedDealIds.map((id) => adminApi.deals.delete(token, id)))
      const failedIds = selectedDealIds.filter((_, index) => results[index].status === 'rejected')
      await load()
      setSelectedDealIds(failedIds)
      if (failedIds.length) {
        setDealsError(`${results.length - failedIds.length} deal(s) deleted; ${failedIds.length} could not be deleted. Retry the selected deals.`)
      }
    } finally {
      setBulkDeleting(false)
    }
  }

  const editDeal = (deal: Deal) => {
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
      display_location: deal.display_location || 'deals',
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
            <label className="form-label">Display Location</label>
            <select className="form-select form-input-md" value={form.display_location} onChange={(e) => setForm({ ...form, display_location: e.target.value })}>
              <option value="offers">Offers</option>
              <option value="deals">Deals of the Week</option>
            </select>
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
            <button type="submit" className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : editing ? 'Save Deal' : 'Create Deal'}</button>
          </div>
        </form>
      </div>

      <div className="card">
        <div className="flex items-center justify-between gap-3 mb-4">
          <h3 className="text-lg font-medium">Deals</h3>
          <button type="button" className="btn btn-error" disabled={selectedDealIds.length === 0 || bulkDeleting} onClick={() => void removeSelected()}>
            {bulkDeleting ? 'Deleting…' : `Delete selected (${selectedDealIds.length})`}
          </button>
        </div>
        {dealsError ? <p className="form-error" role="alert">{dealsError}</p> : null}
        {loading ? <p role="status">Loading deals…</p> : deals.length === 0 ? (
          !dealsError ? (
            <div className="empty-state">
              <p className="text-tertiary">No deals have been created.</p>
            </div>
          ) : null
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr className="table-header">
                  <th className="table-th">
                    <input
                      type="checkbox"
                      aria-label="Select all deals"
                      checked={deals.length > 0 && selectedDealIds.length === deals.length}
                      onChange={(event) => setSelectedDealIds(event.target.checked ? deals.map((deal) => deal.id) : [])}
                    />
                  </th>
                  <th className="table-th">Image</th>
                  <th className="table-th">Title</th>
                  <th className="table-th">Type</th>
                  <th className="table-th">Original Price</th>
                  <th className="table-th">Deal Price</th>
                  <th className="table-th">Discount</th>
                  <th className="table-th">Display Location</th>
                  <th className="table-th">Status</th>
                  <th className="table-th">Actions</th>
                </tr>
              </thead>
              <tbody>
                {deals.map((deal) => (
                  <tr key={deal.id} className="table-row table-row-hover">
                    <td className="table-td">
                      <input
                        type="checkbox"
                        aria-label={`Select deal ${deal.title}`}
                        checked={selectedDealIds.includes(deal.id)}
                        onChange={(event) => setSelectedDealIds((current) => event.target.checked
                          ? [...current, deal.id]
                          : current.filter((id) => id !== deal.id))}
                      />
                    </td>
                    <td className="table-td">
                      <img src={deal.image_url || defaultHero.image_url} alt="" width="60" height="40" className="rounded-lg object-cover" />
                    </td>
                    <td className="table-td"><span className="font-medium">{deal.title}</span></td>
                    <td className="table-td"><span className="badge badge-primary">{deal.deal_type}</span></td>
                    <td className="table-td"><del>{formatKsh(Number(deal.original_price || 0))}</del></td>
                    <td className="table-td"><strong className="text-accent">{formatKsh(Number(deal.deal_price || 0))}</strong></td>
                    <td className="table-td">{deal.discount_info || `${Math.round((1 - Number(deal.deal_price || 0) / Number(deal.original_price || 1)) * 100)}%`}</td>
                    <td className="table-td">{deal.display_location === 'offers' ? 'Offers' : 'Deals of the Week'}</td>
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
  const [slides, setSlides] = useState<AdminHeroSlide[]>([])
  const [products, setProducts] = useState<Product[]>([])
  const [editing, setEditing] = useState<number | null>(null)
  const [form, setForm] = useState({
    image_name: '',
    title: '',
    subtitle: '',
    description: '',
    image_url: '',
    cta_label: '',
    cta_url: '',
    product_id: '',
    sort_order: '0',
    is_published: true,
    text_alignment: 'left',
    alt_text: '',
  })
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(0)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return
    try {
      const [heroPayload, productPayload] = await Promise.all([
        fetch(apiUrl('admin/content/hero'), { headers: { Authorization: `Bearer ${token}` } }),
        adminApi.products.list(token),
      ])
      if (heroPayload.ok) {
        const payload = await heroPayload.json()
        setSlides(Array.isArray(payload.slides) ? payload.slides : [])
      }
      setProducts(Array.isArray(productPayload.products) ? productPayload.products : [])
    } catch {
      setError('Failed to load hero slides')
    }
  }

  useEffect(() => { void load() }, [])

  const handleImageUpload = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (file) {
      if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
        setError('Please select a JPG, PNG, or WebP image.')
        return
      }
      if (file.size > 5 * 1024 * 1024) {
        setError('Image must be 5 MB or smaller.')
        return
      }
      setUploading(true)
      setUploadProgress(0)
      uploadAdminImage(file)
        .then((url) => {
          setUploadProgress(100)
          setForm((current) => ({ ...current, image_url: url }))
        })
        .catch((err) => setError(err instanceof Error ? err.message : 'Upload failed'))
        .finally(() => {
          setUploading(false)
          setUploadProgress(0)
        })
    }
  }

  const removeImage = () => setForm((current) => ({ ...current, image_url: '' }))

  const reset = () => {
    setEditing(null)
    setForm({
      image_name: '',
      title: '',
      subtitle: '',
      description: '',
      image_url: '',
      cta_label: '',
      cta_url: '',
      product_id: '',
      sort_order: '0',
      is_published: true,
      text_alignment: 'left',
      alt_text: '',
    })
    setError('')
    setSuccess('')
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    setSuccess('')
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setError('Administrator session is missing.')
      return
    }
    if (!form.image_url) {
      setError('An image is required.')
      return
    }
    if (!form.title.trim()) {
      setError('A title is required.')
      return
    }
    const payload = {
      image_name: form.image_name,
      title: form.title,
      subtitle: form.subtitle,
      description: form.description,
      image_url: form.image_url,
      cta_label: form.cta_label,
      cta_url: form.cta_url,
      product_id: form.product_id ? Number(form.product_id) : null,
      sort_order: Number(form.sort_order || 0),
      is_published: form.is_published,
      text_alignment: form.text_alignment,
      alt_text: form.alt_text,
    }
    try {
      const response = await fetch(apiUrl(editing ? 'admin/content/hero' : 'admin/content/hero'), {
        method: editing ? 'PUT' : 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(editing ? { ...payload, id: editing } : payload),
      })
      const result = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(result.error || 'Unable to save slide.')
      setSuccess(editing ? 'Slide updated successfully.' : 'Slide created successfully.')
      reset()
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save slide.')
    }
  }

  const remove = async (slideId: number) => {
    if (!window.confirm('Delete this slide? This action cannot be undone.')) return
    setError('')
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setError('Administrator session is missing.')
      return
    }
    try {
      await adminApi.hero.delete(token, slideId)
      setSuccess('Slide deleted successfully.')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete slide.')
    }
  }

  const startEdit = (slide: typeof slides[0]) => {
    setEditing(slide.id)
    setForm({
      image_name: slide.image_name || '',
      title: slide.title || '',
      subtitle: slide.subtitle || '',
      description: slide.description || '',
      image_url: slide.image_url || '',
      cta_label: slide.cta_label || '',
      cta_url: slide.cta_url || '',
      product_id: slide.product_id ? String(slide.product_id) : '',
      sort_order: String(slide.sort_order ?? 0),
      is_published: slide.is_published !== false,
      text_alignment: slide.text_alignment || 'left',
      alt_text: slide.alt_text || '',
    })
    setError('')
    setSuccess('')
  }

  const stats = {
    total: slides.length,
    active: slides.filter(s => s.is_published).length,
    inactive: slides.filter(s => !s.is_published).length,
  }

  return (
    <div className="admin-section">
      {/* Page Header with Stats */}
      <div className="page-header">
        <div className="page-header-content">
          <p className="section-kicker">Content Management</p>
          <h1 className="page-title">Hero Content</h1>
          <p className="page-subtitle">Manage hero slider images, headings, and call-to-action content for the homepage.</p>
        </div>
        <div className="page-header-actions">
          <div className="admin-metrics-grid" style={{gridTemplateColumns: 'repeat(3, 1fr)', gap: '12px', marginRight: '16px'}}>
            <div className="stat-card">
              <div className="stat-card-header">
                <span className="stat-card-label">Total Slides</span>
              </div>
              <div className="stat-card-body">
                <p className="stat-card-value">{stats.total}</p>
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-card-header">
                <span className="stat-card-label">Active</span>
              </div>
              <div className="stat-card-body">
                <p className="stat-card-value" style={{color: 'var(--admin-success)'}}>{stats.active}</p>
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-card-header">
                <span className="stat-card-label">Inactive</span>
              </div>
              <div className="stat-card-body">
                <p className="stat-card-value" style={{color: 'var(--admin-text-muted)'}}>{stats.inactive}</p>
              </div>
            </div>
          </div>
          <button className="btn btn-primary" onClick={reset}>
            <Plus size={18} />
            Add New Slide
          </button>
        </div>
      </div>

      {/* Creation/Editing Panel - Two Column Layout */}
      <div className="card mb-6">
        <div className="card-header">
          <h3>{editing ? 'Edit Hero Slide' : 'Create New Hero Slide'}</h3>
          {editing && <span className="badge badge-primary">Editing Slide #{editing}</span>}
        </div>
        <div className="card-body">
          <form onSubmit={submit} className="hero-form-grid" style={{display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '24px', alignItems: 'start'}}>
            {/* LEFT COLUMN - Image Upload */}
            <div className="hero-image-panel" style={{display: 'flex', flexDirection: 'column', gap: '16px'}}>
              <div className="form-group">
                <label className="form-label">Slide Image <span style={{color: 'var(--admin-error)'}}>*</span></label>
                <div className="image-upload-area" style={{border: '2px dashed var(--admin-border)', borderRadius: 'var(--admin-radius-lg)', padding: '24px', textAlign: 'center', background: 'var(--admin-bg)', position: 'relative', minHeight: '200px', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: '12px'}}>
                  {form.image_url ? (
                    <>
                      <img src={form.image_url} alt="Slide preview" style={{maxWidth: '100%', maxHeight: '280px', objectFit: 'contain', borderRadius: 'var(--admin-radius)', boxShadow: 'var(--admin-shadow)'}} />
                      <div style={{display: 'flex', gap: '8px', marginTop: '8px'}}>
                        <button type="button" className="btn btn-secondary btn-sm" onClick={removeImage}>
                          <Trash2 size={16} /> Remove
                        </button>
                        <button type="button" className="btn btn-ghost btn-sm" onClick={() => document.getElementById('hero-image-upload')?.click()}>
                          <RotateCcw size={16} /> Replace
                        </button>
                      </div>
                    </>
                  ) : (
                    <>
                      <div style={{fontSize: '3rem', color: 'var(--admin-text-muted)', marginBottom: '8px'}}><Image size={48} /></div>
                      <p style={{color: 'var(--admin-text-secondary)', margin: '0 0 16px'}}>Drag & drop or click to upload</p>
                      <p style={{fontSize: '0.75rem', color: 'var(--admin-text-muted)', margin: 0}}>JPG, PNG, WebP · Max 5 MB · Recommended: 1920×1080</p>
                      <input id="hero-image-upload" type="file" accept="image/*" className="sr-only" onChange={handleImageUpload} disabled={uploading} />
                      <label htmlFor="hero-image-upload" className="btn btn-primary" style={{cursor: uploading ? 'not-allowed' : 'pointer'}}>
                        <Upload size={18} /> {uploading ? `Uploading... ${uploadProgress}%` : 'Choose Image'}
                      </label>
                    </>
                  )}
                  {uploading && (
                    <div style={{width: '100%', maxWidth: '300px', marginTop: '8px'}}>
                      <div style={{height: '6px', background: 'var(--admin-border)', borderRadius: '3px', overflow: 'hidden'}}>
                        <div style={{width: `${uploadProgress}%`, height: '100%', background: 'var(--admin-primary)', transition: 'width 0.3s ease'}}></div>
                      </div>
                      <p style={{fontSize: '0.7rem', color: 'var(--admin-text-muted)', marginTop: '4px', textAlign: 'center'}}>Uploading... {uploadProgress}%</p>
                    </div>
                  )}
                </div>
              </div>
              <div className="form-group">
                <label className="form-label">Image Name (Internal)</label>
                <input type="text" className="form-input form-input-md" value={form.image_name} onChange={(e) => setForm({ ...form, image_name: e.target.value })} placeholder="e.g., fresh-fish-hero-01" />
                <p className="form-hint">Internal name for admin identification only.</p>
              </div>
            </div>

            {/* RIGHT COLUMN - Hero Content */}
            <div className="hero-content-panel" style={{display: 'flex', flexDirection: 'column', gap: '16px'}}>
              <div className="form-group">
                <label className="form-label">Main Heading <span style={{color: 'var(--admin-error)'}}>*</span></label>
                <input type="text" className="form-input form-input-md" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="e.g., Fresh from Lake Victoria" required />
              </div>
              <div className="form-group">
                <label className="form-label">Subtitle</label>
                <input type="text" className="form-input form-input-md" value={form.subtitle} onChange={(e) => setForm({ ...form, subtitle: e.target.value })} placeholder="e.g., FRESH FROM LAKE VICTORIA" />
              </div>
              <div className="form-group">
                <label className="form-label">Description</label>
                <textarea rows={3} className="form-textarea" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="Supporting text displayed beneath the main heading." />
              </div>
              <div className="form-group">
                <label className="form-label">Slide Order</label>
                <input type="number" className="form-input form-input-md" value={form.sort_order} onChange={(e) => setForm({ ...form, sort_order: e.target.value })} min="0" />
                <p className="form-hint">Lower numbers appear first. Use 0 for first position.</p>
              </div>
              <div className="form-group">
                <label className="form-label">Button Text (CTA)</label>
                <input type="text" className="form-input form-input-md" value={form.cta_label} onChange={(e) => setForm({ ...form, cta_label: e.target.value })} placeholder="e.g., Shop Now" />
              </div>
              <div className="form-group">
                <label className="form-label">Button Destination URL</label>
                <input type="text" className="form-input form-input-md" value={form.cta_url} onChange={(e) => setForm({ ...form, cta_url: e.target.value })} placeholder="/shop or https://example.com" />
                <p className="form-hint">Relative path (e.g., /shop) or absolute URL.</p>
              </div>
              <div className="form-group">
                <label className="form-label">Linked Product (Optional)</label>
                <select className="form-select form-input-md" value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })}>
                  <option value="">No linked product (uses CTA URL)</option>
                  {products.map((product) => <option key={product.id} value={product.id}>{product.name} — {product.category}</option>)}
                </select>
                <p className="form-hint">When selected, the CTA button will navigate to this product's category. Leave empty to use the CTA URL above.</p>
              </div>
              <div className="form-group">
                <label className="form-label">Text Alignment</label>
                <select className="form-select form-input-md" value={form.text_alignment} onChange={(e) => setForm({ ...form, text_alignment: e.target.value })}>
                  <option value="left">Left</option>
                  <option value="center">Center</option>
                  <option value="right">Right</option>
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Alt Text (Accessibility)</label>
                <input type="text" className="form-input form-input-md" value={form.alt_text} onChange={(e) => setForm({ ...form, alt_text: e.target.value })} placeholder="Brief description of the image for screen readers" />
              </div>
              <div className="form-group">
                <label className="form-label flex items-center gap-2">
                  <input type="checkbox" checked={form.is_published} onChange={(e) => setForm({ ...form, is_published: e.target.checked })} className="w-4 h-4 accent-primary" />
                  Active (visible on homepage)
                </label>
              </div>
              <div className="form-group" style={{display: 'flex', gap: '12px', justifyContent: 'flex-end', paddingTop: '8px', borderTop: '1px solid var(--admin-border)', marginTop: '8px'}}>
                {editing && <button type="button" className="btn btn-secondary" onClick={reset}>Cancel</button>}
                <button type="submit" className="btn btn-primary" disabled={uploading}>
                  {uploading ? 'Uploading...' : (editing ? 'Save Changes' : 'Create Slide')}
                </button>
              </div>
            </div>
          </form>
        </div>
      </div>

      {/* Existing Slides Management - Horizontal Cards */}
      <div className="card">
        <div className="card-header">
          <h3>Existing Hero Slides</h3>
          <span className="text-tertiary text-sm">{slides.length} slide{slides.length !== 1 ? 's' : ''}</span>
        </div>
        <div className="card-body" style={{padding: 0}}>
          {slides.length === 0 ? (
            <div className="empty-state" style={{padding: '48px 24px'}}>
              <Image className="empty-state-icon" size={64} />
              <h3 className="empty-state-title">No hero slides yet</h3>
              <p className="empty-state-message">Create your first hero slide using the form above to feature content on the homepage.</p>
              <button className="btn btn-primary" onClick={reset} style={{marginTop: '16px'}}>
                <Plus size={18} />
                Create Slide
              </button>
            </div>
          ) : (
            <div className="hero-slides-list" style={{display: 'flex', flexDirection: 'column'}}>
              {slides
                .slice()
                .sort((a, b) => (a.sort_order ?? 0) - (b.sort_order ?? 0))
                .map((slide) => (
                  <div key={slide.id} className="hero-slide-row" style={{display: 'flex', alignItems: 'center', gap: '16px', padding: '16px 20px', borderBottom: '1px solid var(--admin-border)', transition: 'background var(--admin-transition)'}}>
                    {/* Thumbnail */}
                    <div style={{flexShrink: 0, width: '80px', height: '60px', borderRadius: 'var(--admin-radius)', overflow: 'hidden', background: 'var(--admin-bg)'}}>
                      <img src={slide.image_url || defaultHero.image_url} alt={slide.alt_text || slide.title || 'Hero slide'} style={{width: '100%', height: '100%', objectFit: 'cover'}} />
                    </div>
                    {/* Info */}
                    <div style={{flex: 1, minWidth: 0}}>
                      <div style={{display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px'}}>
                        <span className="font-medium" style={{maxWidth: '300px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}}>{slide.image_name || `Slide #${slide.id}`}</span>
                        <span className={`badge ${slide.is_published ? 'badge-success' : 'badge-neutral'}`} style={{fontSize: '0.65rem'}}>{slide.is_published ? 'Active' : 'Inactive'}</span>
                        <span className="badge badge-neutral" style={{fontSize: '0.65rem'}}>Order {slide.sort_order ?? 0}</span>
                      </div>
                      <h4 className="font-medium truncate" style={{maxWidth: '500px', marginBottom: '2px'}}>{slide.title || 'Untitled'}</h4>
                      <p className="text-tertiary text-sm truncate" style={{maxWidth: '500px'}}>{slide.subtitle || slide.description || 'No description'}</p>
                    </div>
                    {/* Actions */}
                    <div style={{display: 'flex', gap: '8px', flexShrink: 0}}>
                      <button className="btn btn-ghost btn-sm" onClick={() => startEdit(slide)} aria-label="Edit slide">
                        <Edit size={16} /> Edit
                      </button>
                      <button className="btn btn-ghost btn-sm btn-error" onClick={() => void remove(slide.id)} aria-label="Delete slide">
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </div>
                ))}
            </div>
          )}
        </div>
      </div>

      {/* Messages */}
      {error && <div className="form-error" role="alert" style={{marginTop: '16px'}}>{error}</div>}
      {success && <div className="text-success" role="status" style={{marginTop: '16px'}}>{success}</div>}
    </div>
  )
}

function DeliveryLocationsSection() {
  const [zones, setZones] = useState<DeliveryZone[]>([])
  const [allDestinations, setAllDestinations] = useState<DeliveryDestination[]>([])
  const [destinations, setDestinations] = useState<DeliveryDestination[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [activeTab, setActiveTab] = useState<'zones' | 'destinations'>('zones')
  const [destinationSearch, setDestinationSearch] = useState('')
  const [destinationStatus, setDestinationStatus] = useState<'all' | 'active' | 'inactive'>('all')
  const [zoneForm, setZoneForm] = useState<{
    open: boolean
    mode: 'add' | 'edit'
    zone: DeliveryZone | null
    name: string
    fee_kes: string
    minimum_order_amount: string
    dispatch_hub: string
    is_active: boolean
  }>({ open: false, mode: 'add', zone: null, name: '', fee_kes: '', minimum_order_amount: '', dispatch_hub: '', is_active: true })
  const [destForm, setDestForm] = useState<{
    open: boolean
    mode: 'add' | 'edit'
    dest: DeliveryDestination | null
    name: string
    type: string
    corridor: string
    address: string
    zone_id: string
    is_active: boolean
  }>({ open: false, mode: 'add', dest: null, name: '', type: 'apartment', corridor: '', address: '', zone_id: '', is_active: true })
  const [confirm, setConfirm] = useState({ open: false, kind: '' as 'zone' | 'destination', id: 0, name: '' })

  const token = localStorage.getItem('pazuri-admin-token')
  const authHeaders: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {}

  const load = async () => {
    setLoading(true)
    try {
      const [zRes, dRes] = await Promise.all([
        fetch(apiUrl('admin/delivery/zones'), { headers: authHeaders }),
        fetch(apiUrl('admin/delivery/destinations'), { headers: authHeaders }),
      ])
      if (!zRes.ok || !dRes.ok) throw new Error('Failed to load delivery locations')
      setZones((await zRes.json()).zones)
      const all = (await dRes.json()).destinations
      setAllDestinations(all)
      setDestinations(all)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load delivery locations.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  useEffect(() => {
    const search = destinationSearch.trim().toLowerCase()
    setDestinations(allDestinations.filter((destination) => {
      const zone = zones.find((item) => item.id === destination.zone_id)
      const matchesSearch = !search || [destination.name, destination.corridor, destination.address, zone?.name]
        .some((value) => String(value || '').toLowerCase().includes(search))
      const matchesStatus = destinationStatus === 'all'
        || (destinationStatus === 'active' ? destination.is_active : !destination.is_active)
      return matchesSearch && matchesStatus
    }))
  }, [allDestinations, destinationSearch, destinationStatus, zones])

  const zoneNameFor = (zoneId: number) => zones.find((z) => z.id === zoneId)?.name || ''

  const openAddZone = () => setZoneForm({ open: true, mode: 'add', zone: null, name: '', fee_kes: '', minimum_order_amount: '0', dispatch_hub: '', is_active: true })
  const openEditZone = (zone: DeliveryZone) => setZoneForm({
    open: true,
    mode: 'edit',
    zone,
    name: zone.name,
    fee_kes: String(zone.fee_kes),
    minimum_order_amount: String(zone.minimum_order_amount ?? 0),
    dispatch_hub: zone.dispatch_hub,
    is_active: zone.is_active,
  })
  const openAddDest = () => setDestForm({ open: true, mode: 'add', dest: null, name: '', type: 'apartment', corridor: '', address: '', zone_id: String(zones[0]?.id || ''), is_active: true })
  const openEditDest = (dest: DeliveryDestination) => setDestForm({ open: true, mode: 'edit', dest, name: dest.name, type: dest.type, corridor: dest.corridor || '', address: dest.address, zone_id: String(dest.zone_id), is_active: dest.is_active })

  const saveZone = async () => {
    if (!zoneForm.name.trim()) return setError('Zone name is required.')
    const fee = Number(zoneForm.fee_kes)
    if (!Number.isFinite(fee) || fee < 0) return setError('Enter a valid delivery fee.')
    const minimumOrder = Number(zoneForm.minimum_order_amount || 0)
    if (!Number.isFinite(minimumOrder) || minimumOrder < 0) return setError('Enter a valid minimum order amount.')
    const body = {
      name: zoneForm.name.trim(),
      fee_kes: fee,
      minimum_order_amount: minimumOrder,
      dispatch_hub: zoneForm.dispatch_hub.trim(),
      is_active: zoneForm.is_active,
    }
    const res = zoneForm.mode === 'add'
      ? await fetch(apiUrl('admin/delivery/zones'), { method: 'POST', headers: { ...authHeaders, 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      : await fetch(apiUrl(`admin/delivery/zones/${zoneForm.zone!.id}`), { method: 'PUT', headers: { ...authHeaders, 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    if (!res.ok) return setError('Failed to save zone.')
    setZoneForm({ open: false, mode: 'add', zone: null, name: '', fee_kes: '', minimum_order_amount: '0', dispatch_hub: '', is_active: true })
    await load()
  }

  const saveDest = async () => {
    if (!destForm.name.trim()) return setError('Destination name is required.')
    const body = { zone_id: Number(destForm.zone_id), name: destForm.name.trim(), type: destForm.type, corridor: destForm.corridor.trim(), address: destForm.address.trim(), is_active: destForm.is_active }
    const res = destForm.mode === 'add'
      ? await fetch(apiUrl('admin/delivery/destinations'), { method: 'POST', headers: { ...authHeaders, 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      : await fetch(apiUrl(`admin/delivery/destinations/${destForm.dest!.id}`), { method: 'PUT', headers: { ...authHeaders, 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    if (!res.ok) return setError('Failed to save destination.')
    await load()
  }

  const delZone = async () => {
    const res = await fetch(apiUrl(`admin/delivery/zones/${confirm.id}`), { method: 'DELETE', headers: authHeaders })
    if (!res.ok) return setError('Failed to delete zone.')
    setConfirm({ open: false, kind: 'zone', id: 0, name: '' })
    await load()
  }

  const delDest = async () => {
    const res = await fetch(apiUrl(`admin/delivery/destinations/${confirm.id}`), { method: 'DELETE', headers: authHeaders })
    if (!res.ok) return setError('Failed to delete destination.')
    setConfirm({ open: false, kind: 'destination', id: 0, name: '' })
    await load()
  }

  if (loading) return <div className="admin-section" role="status">Loading delivery locations…</div>

  return (
    <div className="delivery-admin-page">
      <header className="delivery-page-header">
        <div>
          <p className="section-kicker">Operations</p>
          <h2>Delivery Locations</h2>
          <p>Manage delivery zones, destinations, fees, and availability.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={activeTab === 'zones' ? openAddZone : openAddDest}>
          <Plus size={16} />
          {activeTab === 'zones' ? 'Add Zone' : 'Add Destination'}
        </button>
      </header>
      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="delivery-summary-grid">
        <article><span>Total zones</span><strong>{zones.length}</strong></article>
        <article><span>Registered destinations</span><strong>{allDestinations.length}</strong></article>
        <article><span>Active zones</span><strong>{zones.filter((zone) => zone.is_active).length}</strong></article>
        <article><span>Inactive zones</span><strong>{zones.filter((zone) => !zone.is_active).length}</strong></article>
      </div>

      <div className="delivery-tabs" role="tablist" aria-label="Delivery location sections">
        <button type="button" role="tab" aria-selected={activeTab === 'zones'} className={activeTab === 'zones' ? 'active' : ''} onClick={() => setActiveTab('zones')}>Delivery Zones</button>
        <button type="button" role="tab" aria-selected={activeTab === 'destinations'} className={activeTab === 'destinations' ? 'active' : ''} onClick={() => setActiveTab('destinations')}>Registered Destinations</button>
      </div>

      {activeTab === 'zones' ? (
        <section className="delivery-panel" role="tabpanel" aria-label="Delivery Zones">
          <div className="delivery-panel-header">
            <div><h3>Delivery Zones</h3><p>Configure service areas and delivery charges.</p></div>
          </div>
          <div className="delivery-desktop-table admin-table-wrap">
            <table className="admin-table delivery-table">
              <thead><tr><th>Zone name</th><th>Destinations</th><th>Fee</th><th>Minimum order</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                {zones.map((zone) => (
                  <tr key={zone.id}>
                    <td><strong>{zone.name}</strong></td>
                    <td>{allDestinations.filter((destination) => destination.zone_id === zone.id).length}</td>
                    <td>{formatKsh(zone.fee_kes)}</td>
                    <td>{formatKsh(zone.minimum_order_amount ?? 0)}</td>
                    <td><span className={zone.is_active ? 'delivery-status active' : 'delivery-status inactive'}>{zone.is_active ? 'Active' : 'Inactive'}</span></td>
                    <td>
                      <div className="delivery-row-actions">
                        <button type="button" className="btn btn-sm btn-secondary" onClick={() => openEditZone(zone)}>Edit</button>
                        <button type="button" className="btn btn-sm btn-error" onClick={() => setConfirm({ open: true, kind: 'zone', id: zone.id, name: zone.name })}>Delete</button>
                      </div>
                    </td>
                  </tr>
                ))}
                {zones.length === 0 && <tr><td colSpan={6}>No zones registered.</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="delivery-mobile-list">
            {zones.map((zone) => (
              <article className="delivery-mobile-card" key={zone.id}>
                <div><span>Zone</span><strong>{zone.name}</strong></div>
                <dl>
                  <div><dt>Destinations</dt><dd>{allDestinations.filter((destination) => destination.zone_id === zone.id).length}</dd></div>
                  <div><dt>Fee</dt><dd>{formatKsh(zone.fee_kes)}</dd></div>
                  <div><dt>Minimum order</dt><dd>{formatKsh(zone.minimum_order_amount ?? 0)}</dd></div>
                  <div><dt>Status</dt><dd><span className={zone.is_active ? 'delivery-status active' : 'delivery-status inactive'}>{zone.is_active ? 'Active' : 'Inactive'}</span></dd></div>
                </dl>
                <div className="delivery-row-actions">
                  <button type="button" className="btn btn-sm btn-secondary" onClick={() => openEditZone(zone)}>Edit</button>
                  <button type="button" className="btn btn-sm btn-error" onClick={() => setConfirm({ open: true, kind: 'zone', id: zone.id, name: zone.name })}>Delete</button>
                </div>
              </article>
            ))}
            {zones.length === 0 && <p className="delivery-empty">No zones registered.</p>}
          </div>
        </section>
      ) : (
        <section className="delivery-panel" role="tabpanel" aria-label="Registered Destinations">
          <div className="delivery-panel-header delivery-destination-header">
            <div><h3>Registered Destinations</h3><p>Search locations and assign them to delivery zones.</p></div>
            <div className="delivery-filters">
              <label>
                <span className="sr-only">Search destinations</span>
                <Search size={16} />
                <input value={destinationSearch} onChange={(event) => setDestinationSearch(event.target.value)} placeholder="Search destinations" />
              </label>
              <select value={destinationStatus} onChange={(event) => setDestinationStatus(event.target.value as 'all' | 'active' | 'inactive')}>
                <option value="all">All status</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>
            </div>
          </div>
          <div className="delivery-desktop-table admin-table-wrap">
            <table className="admin-table delivery-table">
              <thead><tr><th>Destination</th><th>Delivery zone</th><th>Fee</th><th>Registered</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                {destinations.map((destination) => {
                  const zone = zones.find((item) => item.id === destination.zone_id)
                  return (
                    <tr key={destination.id}>
                      <td><strong>{destination.name}</strong>{destination.corridor && <span className="delivery-cell-subtitle">{destination.corridor}</span>}</td>
                      <td>{zoneNameFor(destination.zone_id) || '—'}</td>
                      <td>{zone ? formatKsh(zone.fee_kes) : '—'}</td>
                      <td>{destination.created_at ? new Date(destination.created_at).toLocaleDateString() : '—'}</td>
                      <td><span className={destination.is_active ? 'delivery-status active' : 'delivery-status inactive'}>{destination.is_active ? 'Active' : 'Inactive'}</span></td>
                      <td>
                        <div className="delivery-row-actions">
                          <button type="button" className="btn btn-sm btn-secondary" onClick={() => openEditDest(destination)}>Edit</button>
                          <button type="button" className="btn btn-sm btn-error" onClick={() => setConfirm({ open: true, kind: 'destination', id: destination.id, name: destination.name })}>Delete</button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
                {destinations.length === 0 && <tr><td colSpan={6}>No destinations match this view.</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="delivery-mobile-list">
            {destinations.map((destination) => {
              const zone = zones.find((item) => item.id === destination.zone_id)
              return (
                <article className="delivery-mobile-card" key={destination.id}>
                  <div><span>Destination</span><strong>{destination.name}</strong></div>
                  <dl>
                    <div><dt>Zone</dt><dd>{zoneNameFor(destination.zone_id) || '—'}</dd></div>
                    <div><dt>Fee</dt><dd>{zone ? formatKsh(zone.fee_kes) : '—'}</dd></div>
                    <div><dt>Registered</dt><dd>{destination.created_at ? new Date(destination.created_at).toLocaleDateString() : '—'}</dd></div>
                    <div><dt>Status</dt><dd><span className={destination.is_active ? 'delivery-status active' : 'delivery-status inactive'}>{destination.is_active ? 'Active' : 'Inactive'}</span></dd></div>
                  </dl>
                  <div className="delivery-row-actions">
                    <button type="button" className="btn btn-sm btn-secondary" onClick={() => openEditDest(destination)}>Edit</button>
                    <button type="button" className="btn btn-sm btn-error" onClick={() => setConfirm({ open: true, kind: 'destination', id: destination.id, name: destination.name })}>Delete</button>
                  </div>
                </article>
              )
            })}
            {destinations.length === 0 && <p className="delivery-empty">No destinations match this view.</p>}
          </div>
        </section>
      )}

      {zoneForm.open && (
        <div className="modal-backdrop" onClick={() => setZoneForm({ open: false, mode: 'add', zone: null, name: '', fee_kes: '', minimum_order_amount: '0', dispatch_hub: '', is_active: true })}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3>{zoneForm.mode === 'add' ? 'Add Delivery Zone' : 'Edit Delivery Zone'}</h3>
            <label><span>Zone name</span><input value={zoneForm.name} onChange={(e) => setZoneForm({ ...zoneForm, name: e.target.value })} /></label>
            <label><span>Delivery fee (KSh)</span><input type="number" value={zoneForm.fee_kes} onChange={(e) => setZoneForm({ ...zoneForm, fee_kes: e.target.value })} /></label>
            <label><span>Minimum order amount (KSh)</span><input type="number" min="0" value={zoneForm.minimum_order_amount} onChange={(e) => setZoneForm({ ...zoneForm, minimum_order_amount: e.target.value })} /></label>
            <label><span>Dispatch hub</span><input value={zoneForm.dispatch_hub} onChange={(e) => setZoneForm({ ...zoneForm, dispatch_hub: e.target.value })} /></label>
            <label><span>Status</span><select value={zoneForm.is_active ? 'active' : 'inactive'} onChange={(e) => setZoneForm({ ...zoneForm, is_active: e.target.value === 'active' })}><option value="active">Active</option><option value="inactive">Inactive</option></select></label>
            <div className="modal-actions">
              <button type="button" className="btn btn-ghost" onClick={() => setZoneForm({ open: false, mode: 'add', zone: null, name: '', fee_kes: '', minimum_order_amount: '0', dispatch_hub: '', is_active: true })}>Cancel</button>
              <button type="button" className="btn btn-primary" onClick={saveZone}>Save Zone</button>
            </div>
          </div>
        </div>
      )}
      {destForm.open && (
        <div className="modal-backdrop" onClick={() => setDestForm({ open: false, mode: 'add', dest: null, name: '', type: 'apartment', corridor: '', address: '', zone_id: String(zones[0]?.id || ''), is_active: true })}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3>{destForm.mode === 'add' ? 'Add Destination' : 'Edit Destination'}</h3>
            <label><span>Destination name</span><input value={destForm.name} onChange={(e) => setDestForm({ ...destForm, name: e.target.value })} /></label>
            <label><span>Type</span><select value={destForm.type} onChange={(e) => setDestForm({ ...destForm, type: e.target.value })}>
              <option>apartment</option><option>estate</option><option>landmark</option><option>commercial_landmark</option><option>mixed_residence</option>
            </select></label>
            <label><span>Corridor / area</span><input value={destForm.corridor} onChange={(e) => setDestForm({ ...destForm, corridor: e.target.value })} /></label>
            <label><span>Address</span><input value={destForm.address} onChange={(e) => setDestForm({ ...destForm, address: e.target.value })} /></label>
            <label><span>Zone</span><select value={destForm.zone_id} onChange={(e) => setDestForm({ ...destForm, zone_id: e.target.value })}>
              {zones.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
            </select></label>
            <label><span>Status</span><select value={destForm.is_active ? 'active' : 'inactive'} onChange={(e) => setDestForm({ ...destForm, is_active: e.target.value === 'active' })}><option value="active">Active</option><option value="inactive">Inactive</option></select></label>
            <div className="modal-actions">
              <button type="button" className="btn btn-ghost" onClick={() => setDestForm({ open: false, mode: 'add', dest: null, name: '', type: 'apartment', corridor: '', address: '', zone_id: String(zones[0]?.id || ''), is_active: true })}>Cancel</button>
              <button type="button" className="btn btn-primary" onClick={saveDest}>Save Destination</button>
            </div>
          </div>
        </div>
      )}
      {confirm.open && (
        <div className="modal-backdrop" onClick={() => setConfirm({ open: false, kind: 'zone', id: 0, name: '' })}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3>Delete {confirm.kind === 'zone' ? 'zone' : 'destination'}?</h3>
            <p>Deleting <strong>{confirm.name}</strong> cannot be undone. Orders that referenced it keep their records.</p>
            <div className="modal-actions">
              <button type="button" className="btn btn-ghost" onClick={() => setConfirm({ open: false, kind: 'zone', id: 0, name: '' })}>Cancel</button>
              <button type="button" className="btn btn-error" onClick={confirm.kind === 'zone' ? delZone : delDest}>Delete</button>
            </div>
          </div>
        </div>
      )}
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
  const [isMobile, setIsMobile] = useState(() => window.innerWidth <= 760)

  useEffect(() => {
    const updateResponsiveMode = () => setIsMobile(window.innerWidth <= 760)
    window.addEventListener('resize', updateResponsiveMode)
    updateResponsiveMode()
    return () => window.removeEventListener('resize', updateResponsiveMode)
  }, [])

  useEffect(() => {
    if (!drawerOpen) return
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setDrawerOpen(false)
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => {
      document.body.style.overflow = previousOverflow
      window.removeEventListener('keydown', closeOnEscape)
    }
  }, [drawerOpen])

  const toggleAdminNavigation = () => {
    if (isMobile) {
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
    navigate('/admin/login')
  }

  if (authLoading) return <div className="admin-auth-loading" role="status">Verifying administrator access…</div>
  if (!authenticated) return <Navigate to="/admin/login" replace />

  const adminSections = [
    { id: 'Overview', icon: LayoutDashboard, label: 'Overview' },
    { id: 'Hero Section', icon: Image, label: 'Hero Section' },
    { id: 'Products', icon: Box, label: 'Products' },
    { id: 'Orders', icon: ShoppingBag, label: 'Orders' },
    { id: 'Offers', icon: Tag, label: 'Offers' },
    { id: 'Featured Menu', icon: Utensils, label: 'Featured Menu' },
    { id: 'Categories', icon: Layers, label: 'Categories' },
    { id: 'Loyalty', icon: Gift, label: 'Loyalty' },
    { id: 'Blog', icon: Newspaper, label: 'Blog' },
    { id: 'Analytics', icon: Activity, label: 'Analytics' },
    { id: 'Delivery Locations', icon: MapPin, label: 'Delivery Locations' },
    { id: 'Settings', icon: Settings, label: 'Settings' },
  ]

  return (
    <div className={`admin-shell${sidebarCollapsed ? ' sidebar-collapsed' : ''}`}>
      <aside className={`admin-sidebar${drawerOpen ? ' drawer-open' : ''}`} id="admin-navigation" aria-label="Admin navigation">
        <div className="brand-block admin-brand-block"><PazuriBrand iconSize={48} /></div>
        <nav className="sidebar-nav" aria-label="Admin sections">
          <div className="sidebar-nav-group">
            <span className="sidebar-group-label">Main</span>
            {adminSections.slice(0, 5).map((item) => (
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
          </div>
          <div className="sidebar-nav-group">
            <span className="sidebar-group-label">Content</span>
            {adminSections.slice(5, 8).map((item) => (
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
          </div>
          <div className="sidebar-nav-group">
            <span className="sidebar-group-label">Settings</span>
            {adminSections.slice(8).map((item) => (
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
          </div>
          <button key="Logout" type="button" className="sidebar-link logout-link" aria-label="Logout" title={sidebarCollapsed ? 'Logout' : undefined} onClick={handleLogout}>
            <LogOutIcon size={20} />
            <span>Logout</span>
          </button>
        </nav>
      </aside>
      <button type="button" className={`admin-drawer-overlay${drawerOpen ? ' open' : ''}`} aria-label="Close admin navigation" onClick={() => setDrawerOpen(false)} />

      <main className="admin-main-panel">
        <header className="admin-topbar">
          <button
            type="button"
            className="admin-menu-button"
            aria-label={isMobile ? (drawerOpen ? 'Close admin navigation' : 'Open admin navigation') : (sidebarCollapsed ? 'Expand admin sidebar' : 'Collapse admin sidebar')}
            aria-expanded={isMobile ? drawerOpen : !sidebarCollapsed}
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
            <button type="button" className="btn btn-ghost admin-topbar-btn" onClick={() => window.print()} aria-label="Print current section">
              <Printer size={18} />
              <span>Print</span>
            </button>
            <button type="button" className="btn btn-ghost admin-topbar-btn" onClick={() => navigate('/')}>
              <Home size={18} />
              <span>Storefront</span>
            </button>
          </div>
        </header>

        <div className="admin-content-panel">
          <section className="admin-section">
            {section === 'Overview' && <OverviewSection />}
            {section === 'Hero Section' && <HeroSlidesSection />}
            {section === 'Products' && <ProductsSection />}
            {section === 'Orders' && <OrdersSection />}
            {section === 'Offers' && <OffersSection />}
            {section === 'Featured Menu' && <FeaturedMenuSection />}
            {section === 'Categories' && <CategoriesSection />}
            {section === 'Loyalty' && <LoyaltyEnrollmentSection />}
            {section === 'Blog' && <BlogAdminSection />}
            {section === 'Analytics' && <AnalyticsSection />}
            {section === 'Delivery Locations' && <DeliveryLocationsSection />}
            {section === 'Settings' && <SettingsSection />}
          </section>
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
// BLOG ADMIN SECTION
// ============================================================

interface BlogArticle {
  id: number;
  title: string;
  slug: string;
  category: string;
  excerpt: string;
  content: string;
  featured_image: string;
  is_published: boolean;
  published_at: string | null;
  created_at: string;
  updated_at: string;
}

function BlogAdminSection() {
  const [articles, setArticles] = useState<BlogArticle[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<BlogArticle | null>(null)
  const [form, setForm] = useState({
    title: '',
    category: '',
    excerpt: '',
    content: '',
    featured_image: '',
    is_published: false,
  })
  const [showContent, setShowContent] = useState(false)

  const load = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) throw new Error('Administrator session is missing.')
    try {
      const response = await adminApi.blog.list(token)
      setArticles(response.articles || [])
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load blog articles.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load().catch((e) => setError(e instanceof Error ? e.message : 'Failed to load'))
  }, [])

  const reset = () => {
    setEditing(null)
    setForm({ title: '', category: '', excerpt: '', content: '', featured_image: '', is_published: false })
    setShowContent(false)
  }

  const handleImageUpload = async (file: File) => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return
    try {
      const result = await adminApi.blog.upload(token, file)
      setForm(prev => ({ ...prev, featured_image: result.url }))
    } catch (err) {
      window.alert(err instanceof Error ? err.message : 'Upload failed')
    }
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) {
      setError('Administrator session is missing.')
      return
    }
    try {
      const slug = form.title
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/(^-|-$)/g, '')
      const payload = { ...form, slug }
      if (editing) {
        await adminApi.blog.update(token, editing.id, payload)
      } else {
        await adminApi.blog.create(token, payload)
      }
      reset()
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save article.')
    }
  }

  const remove = async (id: number) => {
    if (!window.confirm('Delete this article?')) return
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return
    try {
      await adminApi.blog.delete(token, id)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete article.')
    }
  }

  return (
    <div className="admin-section">
      <div className="page-header">
        <div className="page-header-content">
          <p className="section-kicker">Content</p>
          <h1 className="page-title">Blog Management</h1>
          <p className="page-subtitle">Create and manage blog articles for the Pazuri Fish Journal</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-primary" onClick={() => { reset(); setShowContent(true); }}>
            <Plus size={18} />
            Add Article
          </button>
        </div>
      </div>

      {error && <p className="form-error" role="alert">{error}</p>}
      {loading ? <div className="loading-state"><div className="loading-spinner" /> Loading articles…</div> : (
        <>
          {articles.length === 0 ? (
            <div className="empty-state">
              <FileText className="empty-state-icon" size={64} />
              <h3 className="empty-state-title">No articles yet</h3>
              <p className="empty-state-message">Create your first blog article to share news, recipes, and updates with customers.</p>
              <button className="btn btn-primary" onClick={() => { reset(); setShowContent(true); }}>
                <Plus size={18} />
                Create Article
              </button>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>Title</th>
                    <th>Category</th>
                    <th>Status</th>
                    <th>Published</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {articles.map((article) => (
                    <tr key={article.id}>
                      <td>
                        <div style={{ maxWidth: '300px' }}>
                          <p className="font-medium truncate">{article.title}</p>
                          <p className="text-tertiary text-sm truncate">{article.excerpt}</p>
                        </div>
                      </td>
                      <td>
                        <span className="badge badge-neutral">{article.category || 'General'}</span>
                      </td>
                      <td>
                        <span className={article.is_published ? 'badge badge-success' : 'badge badge-warning'}>
                          {article.is_published ? 'Published' : 'Draft'}
                        </span>
                      </td>
                      <td>{article.published_at ? new Date(article.published_at).toLocaleDateString() : '—'}</td>
                      <td>
                        <div className="flex gap-2">
                          <button
                            className="table-action-btn"
                            onClick={() => {
                              setEditing(article)
                              setForm({
                                title: article.title,
                                category: article.category,
                                excerpt: article.excerpt,
                                content: article.content,
                                featured_image: article.featured_image,
                                is_published: article.is_published,
                              })
                              setShowContent(true)
                            }}
                          >
                            <Edit size={16} /> Edit
                          </button>
                          <button
                            className="table-action-btn delete"
                            onClick={() => void remove(article.id)}
                          >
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
        </>
      )}

      {editing || showContent ? (
        <div className="modal-backdrop" onClick={reset} role="dialog" aria-modal="true" aria-labelledby="blog-modal-title">
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h2 id="blog-modal-title" className="modal-title">{editing ? 'Edit Article' : 'Create Article'}</h2>
              <button className="modal-close" onClick={reset} aria-label="Close">
                <X size={20} />
              </button>
            </div>
            <form onSubmit={submit} className="modal-body">
              <div className="form-group">
                <label className="form-label">Title *</label>
                <input type="text" className="form-input" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required />
              </div>
              <div className="form-group">
                <label className="form-label">Category</label>
                <input type="text" className="form-input" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} placeholder="e.g., Recipes, News, Tips" />
              </div>
              <div className="form-group">
                <label className="form-label">Featured Image</label>
                <div className="flex gap-2 flex-wrap">
                  <input type="text" className="form-input flex-1" value={form.featured_image} onChange={(e) => setForm({ ...form, featured_image: e.target.value })} placeholder="Image URL" />
                  <label className="btn btn-secondary">
                    <Upload size={18} />
                    Upload
                    <input type="file" accept="image/*" className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; if (f) handleImageUpload(f) }} />
                  </label>
                </div>
                {form.featured_image && <img src={form.featured_image} alt="Preview" className="mt-2 h-32 w-auto object-cover rounded-lg" />}
              </div>
              <div className="form-group">
                <label className="form-label">Excerpt *</label>
                <textarea rows={2} className="form-textarea" value={form.excerpt} onChange={(e) => setForm({ ...form, excerpt: e.target.value })} required placeholder="Short summary for listings" />
              </div>
              <div className="form-group">
                <label className="form-label">Content *</label>
                <textarea rows={10} className="form-textarea" value={form.content} onChange={(e) => setForm({ ...form, content: e.target.value })} required placeholder="Full article content (Markdown supported)" />
              </div>
              <div className="form-group">
                <label className="form-label flex items-center gap-2">
                  <input type="checkbox" checked={form.is_published} onChange={(e) => setForm({ ...form, is_published: e.target.checked })} className="w-4 h-4 accent-primary" />
                  Publish immediately
                </label>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={reset}>Cancel</button>
                <button type="submit" className="btn btn-primary">{editing ? 'Save Article' : 'Create Article'}</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </div>
  )
}

// ============================================================
// CUSTOMER LOYALTY DASHBOARD
// ============================================================

function LoyaltyDashboardPage() {
  const navigate = useNavigate()
  const location = useLocation()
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
  const [pinAttempts, setPinAttempts] = useState(0)
  const [pinLockUntil, setPinLockUntil] = useState<number | null>(null)

  const MAX_PIN_ATTEMPTS = 5
  const PIN_LOCK_DURATION = 15 * 60 * 1000 // 15 minutes
  const INACTIVITY_TIMEOUT = 5 * 60 * 1000 // 5 minutes

  const isPinLocked = Boolean(pinLockUntil && Date.now() < pinLockUntil)

  const lockRewardsSession = useCallback(() => {
    if (token) {
      void fetch(apiUrl('loyalty/logout'), {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      }).catch(() => undefined)
    }
    sessionStorage.removeItem('pazuri-loyalty-token')
    setToken(null)
    setAccount(null)
    setSettings(null)
    setTransactions([])
    setHasConsented(false)
    setShowTerms(false)
    setShowPinChange(false)
    setPin('')
    setPinConfirmation('')
    setCurrentPin('')
    setStep('welcome')
  }, [token])

  const validateSession = useCallback(async (authToken: string) => {
    try {
      const response = await fetch(apiUrl('loyalty/me'), {
        headers: { Authorization: `Bearer ${authToken}` },
      })
      return response.ok
    } catch {
      return false
    }
  }, [])

  useEffect(() => {
    if (step !== 'dashboard') return
    let inactivityTimer = window.setTimeout(lockRewardsSession, INACTIVITY_TIMEOUT)
    const resetInactivity = () => {
      window.clearTimeout(inactivityTimer)
      inactivityTimer = window.setTimeout(lockRewardsSession, INACTIVITY_TIMEOUT)
    }
    const handleVisibility = () => {
      if (document.visibilityState === 'hidden') lockRewardsSession()
    }
    const events: Array<keyof WindowEventMap> = ['pointerdown', 'keydown', 'mousemove', 'touchstart']
    events.forEach((eventName) => window.addEventListener(eventName, resetInactivity))
    document.addEventListener('visibilitychange', handleVisibility)
    window.addEventListener('pagehide', lockRewardsSession)
    return () => {
      window.clearTimeout(inactivityTimer)
      events.forEach((eventName) => window.removeEventListener(eventName, resetInactivity))
      document.removeEventListener('visibilitychange', handleVisibility)
      window.removeEventListener('pagehide', lockRewardsSession)
    }
  }, [step, lockRewardsSession])

  useEffect(() => {
    return () => {
      if (step === 'dashboard') lockRewardsSession()
    }
  }, [location.pathname, lockRewardsSession, step])

  // Validate token on mount and periodically when on dashboard
  useEffect(() => {
    if (step !== 'dashboard' || !token) return
    let mounted = true
    const validate = async () => {
      const isValid = await validateSession(token)
      if (mounted && !isValid) {
        lockRewardsSession()
      }
    }
    validate()
    const interval = window.setInterval(validate, 60 * 1000) // Check every minute
    return () => {
      mounted = false
      window.clearInterval(interval)
    }
  }, [step, token, lockRewardsSession, validateSession])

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
    if (isPinLocked) {
      const minutesLeft = Math.ceil((pinLockUntil! - Date.now()) / 60000)
      setError(`Too many failed attempts. Try again in ${minutesLeft} minute(s).`)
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
      if (!response.ok) {
        const newAttempts = pinAttempts + 1
        setPinAttempts(newAttempts)
        if (newAttempts >= MAX_PIN_ATTEMPTS) {
          setPinLockUntil(Date.now() + PIN_LOCK_DURATION)
          setError(`Too many failed attempts. Account locked for 15 minutes.`)
        } else {
          const remaining = MAX_PIN_ATTEMPTS - newAttempts
          throw new Error(payload.error || `Incorrect PIN. ${remaining} attempt(s) remaining.`)
        }
      } else {
        // Reset attempts on successful login
        setPinAttempts(0)
        setPinLockUntil(null)
        sessionStorage.setItem('pazuri-loyalty-token', payload.token)
        setToken(payload.token)
        setAccount(payload.account)
        setSettings(payload.settings)
        setHasConsented(Boolean(payload.has_consented))
        setPin('')
        await loadTransactions(payload.token, 1)
        setStep('dashboard')
      }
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
      setPinAttempts(0)
      setPinLockUntil(null)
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
      setPinAttempts(0)
      setPinLockUntil(null)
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
    sessionStorage.removeItem('pazuri-loyalty-token')
  }, [])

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
            disabled={isPinLocked}
          />
          {isPinLocked && (
            <p className="form-error" role="alert">
              Account temporarily locked. Please wait before trying again.
            </p>
          )}
          {!isPinLocked && pinAttempts > 0 && (
            <p className="form-hint" role="status">
              {MAX_PIN_ATTEMPTS - pinAttempts} attempt(s) remaining before lockout.
            </p>
          )}
          {error && <p className="form-error" role="alert">{error}</p>}
          {notice && <p className="text-success" role="status">{notice}</p>}
          <Button type="submit" fullWidth size="lg" loading={loading} disabled={isPinLocked}>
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
  const currentStage = order ? CUSTOMER_STAGES[getStageFromStatus(order.status)] : null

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
            <div><span>Current status</span><strong>{currentStage?.label || 'Order Placed'}</strong></div>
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
                {order.additional_location_details && (
                  <div><span>Location</span><strong>{order.additional_location_details}</strong></div>
                )}
                {order.building_location_details && (
                  <div><span>Building / Apartment / House</span><strong>{order.building_location_details}</strong></div>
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
        <button className="detail-back-mobile" onClick={() => navigate('/')} aria-label="Back to store homepage">
          <ArrowLeft size={20} strokeWidth={2} />
        </button>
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
            <Button variant="primary" size="lg" fullWidth onClick={() => navigate('/admin/login')}>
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

function PublicBlogPage() {
  const [articles, setArticles] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  useEffect(() => {
    setLoading(true)
    publicApi.blog.list(search ? { search } : undefined)
      .then((data) => setArticles(Array.isArray(data.articles) ? data.articles : []))
      .catch((item) => setError(item instanceof Error ? item.message : 'Unable to load articles'))
      .finally(() => setLoading(false))
  }, [search])
  return (
    <main className="public-blog-page">
      <Container>
        <PageHeader title="Pazuri Fish Journal" kicker="Recipes & seafood education" />
        <div className="blog-search-wrap"><Search size={18} /><Input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search articles" aria-label="Search articles" /></div>
        {loading && <LoadingState />}
        {error && <EmptyState title="Unable to load the blog" description={error} />}
        {!loading && !error && articles.length === 0 && <EmptyState title="No published articles yet" description="Check back soon for fresh recipes and seafood guidance." />}
        <div className="blog-card-grid">
          {articles.map((article) => (
            <article className="blog-card" key={article.id}>
              {article.featured_image && <img src={article.featured_image} alt={article.featured_image_alt || article.title} loading="lazy" />}
              <div className="blog-card-body">
                <span className="blog-category">{article.category}</span>
                <h2><Link to={`/blog/${article.slug}`}>{article.title}</Link></h2>
                <p>{article.short_description}</p>
                <Link className="blog-read-link" to={`/blog/${article.slug}`}>Read article <ArrowRight size={16} /></Link>
              </div>
            </article>
          ))}
        </div>
      </Container>
    </main>
  )
}

function PublicArticlePage() {
  const { slug = '' } = useParams()
  const [article, setArticle] = useState<any>(null)
  const [related, setRelated] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    setLoading(true)
    publicApi.blog.get(slug)
      .then((data) => { setArticle(data.article); setRelated(data.related || []) })
      .catch((item) => setError(item instanceof Error ? item.message : 'Unable to load this article'))
      .finally(() => setLoading(false))
  }, [slug])
  if (loading) return <Container><LoadingState /></Container>
  if (error || !article) return <Container><EmptyState title="Article unavailable" description={error || 'The requested article could not be found.'} /></Container>
  return (
    <main className="public-blog-page public-article-page">
      <Container>
        <Link className="blog-back-link" to="/blog"><ArrowLeft size={17} /> Back to journal</Link>
        {article.featured_image && <img className="article-featured-image" src={article.featured_image} alt={article.featured_image_alt || article.title} />}
        <article className="article-content">
          <span className="blog-category">{article.category}</span>
          <h1>{article.title}</h1>
          <p className="article-byline">By {article.author} · {article.published_at ? new Date(article.published_at).toLocaleDateString() : ''} · {article.views} views</p>
          {article.short_description && <p className="article-deck">{article.short_description}</p>}
          <div dangerouslySetInnerHTML={{ __html: article.content }} />
        </article>
        {related.length > 0 && <section className="related-articles"><h2>Related articles</h2><div className="blog-card-grid">{related.map((item) => <article className="blog-card" key={item.id}><div className="blog-card-body"><span className="blog-category">{item.category}</span><h3><Link to={`/blog/${item.slug}`}>{item.title}</Link></h3></div></article>)}</div></section>}
      </Container>
    </main>
  )
}

type LegalPolicy = {
  version: string
  title: string
  sections: Array<{ title: string; content: string }>
  review_required?: boolean
}

const TERMS_POLICY: LegalPolicy = {
  version: '1.0',
  title: 'Terms and Conditions',
  sections: [
    { title: '1. Introduction and Acceptance', content: 'These Terms and Conditions govern the use of the Pazuri Fish website and the placement of orders. By using the website, creating an account, or submitting an order, you agree to these terms and to any applicable programme rules published by Pazuri Fish.' },
    { title: '2. Eligibility and Customer Information', content: 'Customers must provide accurate, current and complete contact, payment, delivery and ordering information. You are responsible for keeping your account information and PIN confidential and for promptly reporting suspected unauthorised activity or information discrepancies.' },
    { title: '3. Products and Product Descriptions', content: 'Product names, photographs, descriptions, weights, sizes and availability are presented to help customers make informed purchasing decisions. Fish is a natural product, so size, appearance, texture, colour and weight may vary from photographs or prior purchases. Where an item is sold by weight or serving size, the actual supplied quantity is confirmed according to the applicable product and order process.' },
    { title: '4. Pricing and Payments', content: 'Prices are displayed and calculated in Kenyan Shillings (KES). The customer must pay the amount displayed at checkout, including an applicable and confirmed delivery fee. Payment is processed through the payment options made available by Pazuri Fish. M-Pesa or another available payment may require payment verification before it is treated as confirmed. No payment credential or PIN should be shared with Pazuri Fish or other customers.' },
    { title: '5. Order Placement and Confirmation', content: 'Submitting an order is a request to purchase and does not by itself guarantee acceptance. Pazuri Fish may accept, revise or decline a request because of stock availability, delivery availability, payment verification, or an information issue. Customers receive an order confirmation and may receive status or delivery updates by the contact method associated with the order.' },
    { title: '6. Product Preparation and Food Safety', content: 'Fish is a natural food product and may contain bones, including small or less visible bones. Customers must carefully inspect portions before consumption, and children should eat fish only under the supervision of a responsible adult. Customers should follow suitable refrigeration, storage, preparation and cooking instructions. Refrigerated or frozen products should be kept under appropriate temperatures and consumed within the period stated or reasonably indicated for the product. If a product appears spoiled, damaged, contaminated or otherwise unsuitable for consumption, stop using it and contact Pazuri Fish promptly. This clause does not exclude Pazuri Fish’s obligations to handle and supply safe, suitable products in accordance with applicable law.' },
    { title: '7. Delivery and Delivery Locations', content: 'Customers must provide an accurate and accessible delivery location, including the building name, apartment or house number, estate, floor, landmark and any other useful delivery instructions. Delivery times are estimates unless a guaranteed time is expressly confirmed. Delivery charges and delivery zones are displayed according to the applicable delivery information. Customers should provide a working contact number and cooperate with delivery personnel so that the order can be completed safely and promptly.' },
    { title: '8. Cancellations, Refunds and Complaints', content: 'Questions or complaints about an incorrect, missing, damaged, spoiled or unsuitable product should be reported to Pazuri Fish promptly, with the order reference and relevant photographs or details where available. Pazuri Fish will review the circumstances fairly and offer an appropriate remedy under the circumstances, which may include correction, replacement, refund or another resolution required by law. Applicable statutory consumer rights and Kenyan consumer-protection law remain in force; these terms do not create a general no-refund policy.' },
    { title: '9. Loyalty and Rewards Programme', content: 'Participation in the Pazuri Rewards programme is subject to the applicable programme rules displayed on the loyalty pages and in the customer account. Customers must register with accurate information. Points are earned, adjusted or redeemed according to the programme rules and verified order information; published settings control the applicable earning and redemption calculation. Material programme changes should be communicated through the website or an appropriate customer-facing channel.' },
    { title: '10. Customer Responsibilities', content: 'Customers are responsible for reviewing an order before submission, providing accurate contact and delivery information, keeping account credentials secure, and reporting account or order discrepancies promptly. Customers must not misuse the website, interfere with services, submit fraudulent payment information or place an order using another person’s account without authority.' },
    { title: '11. Privacy and Personal Data', content: 'Pazuri Fish handles customer information according to the Privacy Policy and applicable Kenyan data-protection legislation. The Privacy Policy explains the information collected, the purposes of processing, retention principles and customer rights.' },
    { title: '12. Website Availability and Security', content: 'Pazuri Fish may update, maintain or temporarily suspend parts of the website for operational, security or technical reasons. Reasonable efforts are made to keep the service available, but uninterrupted operation cannot be guaranteed. This provision does not exclude responsibilities that cannot lawfully be excluded.' },
    { title: '13. Changes to These Terms', content: 'Pazuri Fish may update these terms as the service or applicable law changes. Updated terms will be published on this page with a revision date. Continued use after a material update may be subject to the then-current acceptance notice.' },
    { title: '14. Contact and Customer Support', content: 'For order, delivery or account support, use the official Pazuri Fish contact telephone number displayed in the website footer or contact the shop at Soleri Apartments, Shop No. 3, Maboko Road, Langata, Nairobi.' },
    { title: '15. Governing Law', content: 'These terms are governed by the applicable laws of Kenya, including relevant consumer-protection and data-protection legislation. Any mandatory rights that cannot lawfully be excluded remain unaffected.' },
  ],
  review_required: true,
}

const PRIVACY_POLICY: LegalPolicy = {
  version: '1.0',
  title: 'Privacy Policy',
  sections: [
    { title: '1. Introduction', content: 'Pazuri Fish collects and handles customer information to process orders, provide delivery and loyalty services, verify payments, support customers and operate the website securely. This policy describes the current privacy practices at a general customer-facing level.' },
    { title: '2. Information We Collect', content: 'The website and order process may collect a customer name, phone number and email address where supplied; the selected delivery area and landmark; building, apartment, house or other delivery instructions; order and delivery history; payment transaction references and payment statuses; loyalty account and transaction information; and basic technical information needed to operate and protect the site. The live order form does not require an email address.' },
    { title: '3. How We Use Customer Information', content: 'Information is used to process and confirm orders, calculate and communicate delivery charges, coordinate delivery, verify available payments, send order updates, manage loyalty and prepaid accounts, respond to complaints, prevent fraud or duplicate transactions, maintain account security and improve the website and customer experience.' },
    { title: '4. Payment Information', content: 'Pazuri Fish uses payment workflows available in the website, including M-Pesa-related records and manual payment verification where required. Customers should not provide a PIN or payment password to the website. Pazuri Fish does not represent that it stores complete card details or card security credentials unless a verified payment integration is introduced and disclosed.' },
    { title: '5. Sharing Customer Information', content: 'Information may be shared only where necessary with delivery personnel to fulfil an order, payment providers or staff verifying a payment, website hosting or infrastructure providers, and other service providers supporting the operation of the business. Customer information is not sold to third parties for their independent marketing.' },
    { title: '6. Data Protection and Security', content: 'Pazuri Fish applies reasonable technical and organisational measures appropriate to the information held, including authentication controls, access restrictions and transaction validation. No system can guarantee absolute security. Customers should use unique PINs and avoid sharing account or payment credentials.' },
    { title: '7. Data Retention', content: 'Customer and transaction information is retained only for as long as reasonably necessary for operational, accounting, contractual, dispute-resolution and legal purposes, or until a valid deletion request is resolved subject to applicable limitations. Final operational retention periods should be confirmed in the business data-retention policy.' },
    { title: '8. Customer Privacy Rights', content: 'Subject to applicable law and exceptions, customers in Kenya may request access to or correction of their personal information and may object to or request deletion of information. Some information may need to be retained for an active order, payment record, complaint, security investigation or legal obligation.' },
    { title: '9. Cookies and Website Technologies', content: 'The website may use browser storage and similar technologies to remember the shopping basket, loyalty session, checkout draft and interface preferences. This is not a claim that every browser technology is used for advertising or tracking.' },
    { title: '10. Children’s Privacy', content: 'Pazuri Fish does not intend to collect personal information directly from children without appropriate lawful authority or consent. Orders and account creation should be completed by an adult or under an appropriate adult-supervised arrangement.' },
    { title: '11. Third-Party Services', content: 'Third-party service providers may include hosting, database, media storage, delivery, payment or communication services where these are actually configured in production. A public provider list should be updated if the production arrangements materially change.' },
    { title: '12. Changes to This Policy', content: 'Pazuri Fish may update this policy for operational, legal or security reasons. The revised version and last-updated date will be shown on this page, and material changes may require renewed customer-facing consent where appropriate.' },
    { title: '13. Contact Information', content: 'For privacy or customer-information requests, use the official Pazuri Fish customer-support telephone number shown in the website footer or visit the shop at Soleri Apartments, Shop No. 3, Maboko Road, Langata, Nairobi.' },
  ],
  review_required: true,
}

function LegalPolicyPage({ kind }: { kind: 'terms' | 'privacy' }) {
  const policy = kind === 'terms' ? TERMS_POLICY : PRIVACY_POLICY
  return (
    <main className="legal-page">
      <Container>
        <Link to="/" className="legal-back-link"><ArrowLeft size={16} /> Back to shopping</Link>
        <article className="legal-document">
          {policy.review_required ? (
            <p className="legal-review-notice" role="note">Please have the final wording reviewed by qualified Kenyan legal counsel before treating it as legally approved.</p>
          ) : null}
          <p className="legal-version">Version {policy.version} · Last updated 10 December 2026</p>
          <h1>{policy.title}</h1>
          {policy.sections.map((section) => (
            <section key={section.title}>
              <h2>{section.title}</h2>
              <p>{section.content}</p>
            </section>
          ))}
          <div className="legal-page-actions">
            <Link to="/terms-and-conditions" className="secondary-button">Terms and Conditions</Link>
            <Link to="/privacy-policy" className="secondary-button">Privacy Policy</Link>
          </div>
        </article>
      </Container>
    </main>
  )
}

function LegalConsentGate() {
  const location = useLocation()
  const [sessionId] = useState(getLegalSessionId)
  const [accepted, setAccepted] = useState(false)
  const [version, setVersion] = useState('')
  const [checked, setChecked] = useState(false)
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const canReadPolicy = location.pathname === '/terms' || location.pathname === '/privacy'
  const isAdminArea = location.pathname.startsWith('/admin')

  useEffect(() => {
    if (canReadPolicy || isAdminArea) {
      setLoading(false)
      return
    }
    let active = true
    setLoading(true)
    fetch(apiUrl(`legal/session/status?session_id=${encodeURIComponent(sessionId)}`))
      .then(async (response) => {
        const payload = await response.json()
        if (!response.ok) throw new Error(payload.error || 'Unable to verify policy acceptance.')
        if (!active) return
        setAccepted(Boolean(payload.accepted))
        setVersion(String(payload.terms_version || ''))
        setError('')
      })
      .catch((loadError: unknown) => {
        if (active) setError(loadError instanceof Error ? loadError.message : 'Unable to verify policy acceptance.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [canReadPolicy, isAdminArea, retry, sessionId])

  const acceptTerms = async () => {
    if (!checked || !version || submitting) return
    setSubmitting(true)
    setError('')
    try {
      const response = await fetch(apiUrl('legal/session/accept'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId, terms_version: version, accepted: true }),
      })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload.error || 'Unable to record acceptance.')
      setAccepted(true)
    } catch (acceptError: unknown) {
      setError(acceptError instanceof Error ? acceptError.message : 'Unable to record acceptance.')
    } finally {
      setSubmitting(false)
    }
  }

  if (canReadPolicy || isAdminArea || accepted) return null
  return (
    <div className="legal-gate-backdrop">
      <section className="legal-gate" role="dialog" aria-modal="true" aria-labelledby="legal-gate-title">
        <ShieldCheck size={30} aria-hidden="true" />
        <p className="legal-version">PAZURI FISH · SESSION CONSENT</p>
        <h1 id="legal-gate-title">Please review our terms</h1>
        <p>To continue browsing in this session, review and accept the current Terms and Conditions. Your acceptance is recorded with its version and time.</p>
        <p><Link to="/terms">Read Terms and Conditions</Link> · <Link to="/privacy">Read Privacy Policy</Link></p>
        {loading ? <p role="status">Checking your consent…</p> : null}
        {error ? <p className="legal-gate-error" role="alert">{error}</p> : null}
        {!loading && error ? <button type="button" className="secondary-button" onClick={() => setRetry((count) => count + 1)}>Retry</button> : null}
        {!loading && !error ? (
          <>
            <label className="legal-gate-check">
              <input type="checkbox" checked={checked} onChange={(event) => setChecked(event.target.checked)} />
              <span>I have read and agree to the Terms and Conditions.</span>
            </label>
            <button type="button" className="primary-button" disabled={!checked || submitting} onClick={() => void acceptTerms()}>
              {submitting ? 'Recording…' : 'Accept and continue'}
            </button>
          </>
        ) : null}
      </section>
    </div>
  )
}

function AppRoot() {
  return (
    <BrowserRouter>
      <PrivacyConsent />
      <Routes>
        <Route path="/" element={<StorefrontPage />} />
        <Route path="/terms" element={<LegalPolicyPage kind="terms" />} />
        <Route path="/privacy" element={<LegalPolicyPage kind="privacy" />} />
        <Route path="/terms-and-conditions" element={<LegalPolicyPage kind="terms" />} />
        <Route path="/privacy-policy" element={<LegalPolicyPage kind="privacy" />} />
        <Route path="/categories" element={<Navigate to="/#categories" replace />} />
        <Route path="/shop" element={<Navigate to="/shop/raw-fish-butchery" replace />} />
        <Route path="/products/:productId" element={<ProductDetailPage />} />
        <Route path="/loyalty" element={<Suspense fallback={<div className="empty-state" role="status"><p>Loading loyalty…</p></div>}><LazyLoyaltyPage /></Suspense>} />
        <Route path="/rewards" element={<Navigate to="/loyalty" replace />} />
        <Route path="/offers" element={<Suspense fallback={<div className="empty-state" role="status"><p>Loading offers…</p></div>}><LazyOffersPage /></Suspense>} />
        <Route path="/deals-of-the-week" element={<Suspense fallback={<div className="empty-state" role="status"><p>Loading deals…</p></div>}><LazyDealsOfTheWeekPage /></Suspense>} />
        <Route path="/account" element={<Suspense fallback={<div className="empty-state" role="status"><p>Loading account…</p></div>}><LazyLoyaltyPage /></Suspense>} />
        <Route path="/wallet" element={<Navigate to="/account" replace />} />
        <Route path="/orders" element={<Navigate to="/track" replace />} />
        <Route path="/blog" element={<PublicBlogPage />} />
        <Route path="/blog/:slug" element={<PublicArticlePage />} />
        <Route path="/admin" element={<AdminDashboardPage />} />
        <Route path="/admin/dashboard" element={<Navigate to="/admin" replace />} />
        <Route path="/admin/login" element={<AdminLoginPage />} />
        <Route path="/admin/register" element={<AdminRegisterPage />} />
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
function AnalyticsSection() {
  return (
    <div className="section">
      <div className="page-header">
        <div>
          <p className="section-kicker">Analytics</p>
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

function FeaturedMenuSection() {
  const [config, setConfig] = useState<FeaturedMenuConfig>({
    brand_heading: 'Pazuri Fish',
    delivery_tagline: 'Fresh Delivery Every Day',
    section_title: 'Our Best Sellers & Combos',
    cta_text: 'Shop All Meals →',
    cta_url: '/shop',
    footer_note: 'Free delivery on orders over Ksh 2,000. Delivered fresh daily.',
    items: [],
    next_id: 5,
  })
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [previewMode, setPreviewMode] = useState<'desktop' | 'mobile'>('desktop')

  useEffect(() => {
    const loadConfig = async () => {
      try {
        const token = localStorage.getItem('pazuri-admin-token')
        if (!token) return
        const response = await fetch(apiUrl('settings'), { headers: { Authorization: `Bearer ${token}` } })
        const payload = await response.json()
        if (payload.settings?.featured_menu_config) {
          const fm = payload.settings.featured_menu_config
          setConfig(prev => ({
            ...prev,
            ...fm,
            items: fm.items || prev.items,
          }))
        }
      } catch (error) {
        console.error('Failed to load featured menu config:', error)
      } finally {
        setLoading(false)
      }
    }
    loadConfig()
  }, [])

  const updateConfig = (updates: Partial<FeaturedMenuConfig>) => {
    setConfig(prev => ({ ...prev, ...updates }))
  }

  const updateItem = (index: number, field: string, value: any) => {
    setConfig(prev => {
      const newItems = [...prev.items]
      newItems[index] = { ...newItems[index], [field]: value }
      return { ...prev, items: newItems }
    })
  }

  const addItem = () => {
    setConfig(prev => ({
      ...prev,
      items: [
        ...prev.items,
        { id: prev.next_id, name: '', price: 0, image_url: '', visible: true, display_order: prev.items.length + 1 }
      ],
      next_id: prev.next_id + 1,
    }))
  }

  const removeItem = (index: number) => {
    setConfig(prev => ({
      ...prev,
      items: prev.items.filter((_, i) => i !== index).map((item, i) => ({ ...item, display_order: i + 1 }))
    }))
  }

  const moveItem = (fromIndex: number, toIndex: number) => {
    setConfig(prev => {
      const newItems = [...prev.items]
      const [removed] = newItems.splice(fromIndex, 1)
      newItems.splice(toIndex, 0, removed)
      return { ...prev, items: newItems.map((item, i) => ({ ...item, display_order: i + 1 })) }
    })
  }

  const handleImageUpload = async (file: File, itemIndex: number) => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return
    const formData = new FormData()
    formData.append('file', file)
    try {
      const response = await fetch(apiUrl('admin/uploads'), {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: formData,
      })
      const payload = await response.json()
      if (payload.image_url) {
        updateItem(itemIndex, 'image_url', payload.image_url)
      }
    } catch (error) {
      console.error('Image upload failed:', error)
    }
  }

  const saveAndPublish = async () => {
    const token = localStorage.getItem('pazuri-admin-token')
    if (!token) return
    
    // Validate
    const visibleItems = config.items.filter(item => item.visible && item.name.trim() && item.price > 0)
    if (visibleItems.length === 0) {
      setMessage('At least one visible item with name and price is required.')
      return
    }

    setSaving(true)
    setMessage('')
    try {
      const response = await fetch(apiUrl('admin/settings'), {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ featured_menu_config: config }),
      })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload.error || 'Save failed')
      
      // Dispatch event to refresh storefront
      window.dispatchEvent(new CustomEvent('pazuri-menu-updated', { detail: config }))
      setMessage('Featured Menu published successfully!')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Failed to publish')
    } finally {
      setSaving(false)
    }
  }

  // Calculate active items for display
  const activeItems = config.items.filter(item => item.visible && item.name.trim() && item.price > 0)
  const displayItems = activeItems.slice(0, 4)

  if (loading) {
    return (
      <div className="admin-section">
        <div className="admin-loading">Loading Featured Menu configuration…</div>
      </div>
    )
  }

  return (
    <div className="section featured-menu-admin">
      <div className="page-header">
        <div className="page-header-content">
          <p className="section-kicker">Featured Menu</p>
          <h1 className="page-title">Homepage Featured Menu</h1>
          <p className="page-subtitle">Manage the Best Sellers & Combos section on the homepage</p>
        </div>
      </div>

      {message && (
        <div className={`admin-alert ${message.startsWith('Failed') || message.startsWith('At least') ? 'error' : 'success'}`}>
          {message}
        </div>
      )}

      <div className="admin-grid">
        {/* Editor Panel */}
        <div className="admin-neu-card">
          <h3 className="card-title">Menu Configuration</h3>
          
          <div className="form-grid">
            <div className="form-group">
              <label className="form-label">Brand Heading</label>
              <input 
                type="text" 
                className="form-input" 
                value={config.brand_heading} 
                onChange={(e) => updateConfig({ brand_heading: e.target.value })}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Delivery Tagline</label>
              <input 
                type="text" 
                className="form-input" 
                value={config.delivery_tagline} 
                onChange={(e) => updateConfig({ delivery_tagline: e.target.value })}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Section Title</label>
              <input 
                type="text" 
                className="form-input" 
                value={config.section_title} 
                onChange={(e) => updateConfig({ section_title: e.target.value })}
              />
            </div>
            <div className="form-group">
              <label className="form-label">CTA Button Text</label>
              <input 
                type="text" 
                className="form-input" 
                value={config.cta_text} 
                onChange={(e) => updateConfig({ cta_text: e.target.value })}
              />
            </div>
            <div className="form-group">
              <label className="form-label">CTA Destination URL</label>
              <input 
                type="text" 
                className="form-input" 
                value={config.cta_url} 
                onChange={(e) => updateConfig({ cta_url: e.target.value })}
                placeholder="/shop"
              />
            </div>
            <div className="form-group">
              <label className="form-label">Footer Delivery Note</label>
              <input 
                type="text" 
                className="form-input" 
                value={config.footer_note} 
                onChange={(e) => updateConfig({ footer_note: e.target.value })}
              />
            </div>
          </div>
        </div>

        {/* Menu Items */}
        <div className="admin-neu-card">
          <div className="card-header">
            <h3 className="card-title">Featured Meals</h3>
            <span className="items-count">
              {activeItems.length} active {activeItems.length === 1 ? 'item' : 'items'} • {config.items.length} total
            </span>
          </div>
          
          {config.items.length === 0 ? (
            <div className="empty-prompt">
              <p>No meals configured yet. Click "Add Meal" to get started.</p>
            </div>
          ) : (
            <div className="items-list">
              {config.items.map((item, index) => (
                <div key={item.id} className="item-row">
                  <div className="item-drag-handle" onMouseDown={(e) => e.preventDefault()}>
                    <GripVertical size={18} />
                  </div>
                  <div className="item-preview">
                    {item.image_url ? (
                      <img src={item.image_url} alt={item.name} className="item-thumb" />
                    ) : (
                      <div className="item-thumb placeholder">🍽️</div>
                    )}
                  </div>
                  <div className="item-fields">
                    <input
                      type="text"
                      className="form-input item-name"
                      placeholder="Meal name"
                      value={item.name}
                      onChange={(e) => updateItem(index, 'name', e.target.value)}
                    />
                    <input
                      type="number"
                      className="form-input item-price"
                      placeholder="Price (Ksh)"
                      value={item.price}
                      onChange={(e) => updateItem(index, 'price', Math.max(0, Number(e.target.value)))}
                      min="0"
                    />
                    <div className="item-image-upload">
                      <input
                        type="text"
                        className="form-input"
                        placeholder="Image URL"
                        value={item.image_url}
                        onChange={(e) => updateItem(index, 'image_url', e.target.value)}
                      />
                      <label className="btn btn-secondary btn-sm">
                        <Upload size={14} />
                        Upload
                        <input
                          type="file"
                          accept="image/*"
                          className="sr-only"
                          onChange={(e) => {
                            const file = e.target.files?.[0]
                            if (file) handleImageUpload(file, index)
                          }}
                        />
                      </label>
                    </div>
                    <label className="item-visibility">
                      <input
                        type="checkbox"
                        checked={item.visible}
                        onChange={(e) => updateItem(index, 'visible', e.target.checked)}
                      />
                      <span>Visible</span>
                    </label>
                  </div>
                  <div className="item-actions">
                    <button 
                      type="button" 
                      className="btn btn-ghost btn-sm" 
                      onClick={() => moveItem(index, index - 1)}
                      disabled={index === 0}
                      aria-label="Move up"
                    >
                      <ChevronUp size={14} />
                    </button>
                    <button 
                      type="button" 
                      className="btn btn-ghost btn-sm" 
                      onClick={() => moveItem(index, index + 1)}
                      disabled={index === config.items.length - 1}
                      aria-label="Move down"
                    >
                      <ChevronDown size={14} />
                    </button>
                    <button 
                      type="button" 
                      className="btn btn-ghost btn-sm btn-error" 
                      onClick={() => removeItem(index)}
                      aria-label="Delete meal"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
          
          <div className="card-footer">
            <button type="button" className="btn btn-secondary" onClick={addItem}>
              <Plus size={16} />
              Add Meal
            </button>
          </div>
        </div>

        {/* Live Preview */}
        <div className="admin-neu-card preview-card">
          <div className="card-header">
            <h3 className="card-title">Live Preview</h3>
            <div className="preview-tabs">
              <button 
                className={`preview-tab ${previewMode === 'desktop' ? 'active' : ''}`}
                onClick={() => setPreviewMode('desktop')}
              >
                <Monitor size={14} /> Desktop
              </button>
              <button 
                className={`preview-tab ${previewMode === 'mobile' ? 'active' : ''}`}
                onClick={() => setPreviewMode('mobile')}
              >
                <Smartphone size={14} /> Mobile
              </button>
            </div>
          </div>
          <div className={`preview-container ${previewMode}`}>
            <FeaturedMenuPreview 
              config={config} 
              displayItems={displayItems}
            />
          </div>
        </div>
      </div>

      {/* Save & Publish */}
      <div className="save-bar">
        <button 
          type="button" 
          className="btn btn-primary btn-lg save-btn" 
          onClick={saveAndPublish}
          disabled={saving}
        >
          {saving ? (
            <>
              <Loader2 size={18} className="animate-spin" />
              Publishing…
            </>
          ) : (
            <>
              <Save size={18} />
              Save & Publish
            </>
          )}
        </button>
      </div>
    </div>
  )
}

// Types and preview component
type FeaturedMenuConfig = {
  brand_heading: string
  delivery_tagline: string
  section_title: string
  cta_text: string
  cta_url: string
  footer_note: string
  items: Array<{
    id: number
    name: string
    price: number
    image_url: string
    visible: boolean
    display_order: number
  }>
  next_id: number
}

function FeaturedMenuPreview({ config, displayItems }: { config: FeaturedMenuConfig; displayItems: FeaturedMenuConfig['items'] }) {
  return (
    <div className="featured-menu-preview">
      <div className="preview-header">
        <PazuriBrand iconSize={48} className="preview-brand" />
        <p className="preview-tagline">{config.delivery_tagline}</p>
      </div>
      <h2 className="preview-section-title">{config.section_title}</h2>
      <div className="preview-grid">
        {displayItems.length > 0 ? (
          displayItems.map((item) => (
            <article key={item.id} className="preview-card">
              <div className="preview-image-wrap">
                {item.image_url ? (
                  <img src={item.image_url} alt={item.name} className="preview-image" />
                ) : (
                  <div className="preview-image placeholder">🍽️</div>
                )}
              </div>
              <div className="preview-info">
                <h3 className="preview-name">{item.name}</h3>
                <p className="preview-price">Ksh {item.price.toLocaleString()}</p>
              </div>
            </article>
          ))
        ) : (
          <div className="preview-empty" style={{ gridColumn: '1 / -1' }}>
            <p>No active meals to display.</p>
          </div>
        )}
      </div>
      <div className="preview-footer">
        <button 
          className="preview-cta-btn"
          onClick={() => window.location.href = config.cta_url}
        >
          {config.cta_text}
        </button>
        <p className="preview-footer-note">{config.footer_note}</p>
      </div>
    </div>
  )
}

function AdminProfileSection() {
  return <SettingsSection />
}
