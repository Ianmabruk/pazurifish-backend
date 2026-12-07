import React, { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard,
  Package,
  Tag,
  Image,
  ShoppingBag,
  Users,
  Gift,
  Settings,
  BarChart2,
  Plus,
  Edit,
  Trash2,
  Eye,
  Search,
  ChevronDown,
  ChevronUp,
  ArrowLeft,
  LogOut,
  Menu,
  X,
  Download,
  Upload,
  DollarSign,
  Award,
  CreditCard,
  Wallet,
  Clock,
  AlertCircle,
  CheckCircle,
  XCircle,
  RefreshCw,
  Filter,
  Calendar,
  Star,
  MoreHorizontal,
  ChevronLeft,
  ChevronRight,
  Newspaper,
} from 'lucide-react'
import { adminApi, publicApi, formatKsh, type Product, type Promotion, type HeroContent, type LoyaltyAccount, type LoyaltySettings, type LoyaltyTransaction, type Order, type WalletAccount, type WalletTransaction, type RechargeRequest } from '../storefront/shared'
import { isUnauthorizedError, handleUnauthorizedError } from '../lib/api'
import { Button, Input, Select, Textarea, Badge, Modal, ConfirmDialog, LoadingState, EmptyState, Table, PageHeader, Container, Section, Card, Tabs, TabList, TabTrigger, TabContent } from '../components/SharedComponents'
import PazuriBrand from '../components/PazuriBrand/PazuriBrand'

const TABS = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'products', label: 'Products', icon: Package },
  { id: 'categories', label: 'Categories', icon: Tag },
  { id: 'offers', label: 'Offers', icon: Tag },
  { id: 'hero', label: 'Hero Section', icon: Image },
  { id: 'deals', label: 'Deals of the Week', icon: Star },
  { id: 'orders', label: 'Orders', icon: ShoppingBag },
  { id: 'blog', label: 'Blog Management', icon: Newspaper },
  { id: 'loyalty', label: 'Loyalty', icon: Gift },
  { id: 'wallet', label: 'Wallet & Recharge', icon: Wallet },
  { id: 'settings', label: 'Settings', icon: Settings },
] as const

type TabId = typeof TABS[number]['id']

const CATEGORIES = ['Raw Fish Butchery', 'Fish and Craft Kitchen', 'Combos', 'Others']

export default function AdminDashboard() {
  const navigate = useNavigate()
  const [activeTab, setActiveTab] = useState<TabId>('overview')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  // Data states
  const [overview, setOverview] = useState<any>(null)
  const [products, setProducts] = useState<Product[]>([])
  const [categories, setCategories] = useState<any[]>([])
  const [promotions, setPromotions] = useState<any[]>([])
  const [heroSlides, setHeroSlides] = useState<any[]>([])
  const [deals, setDeals] = useState<any[]>([])
  const [orders, setOrders] = useState<Order[]>([])
  const [loyaltyOverview, setLoyaltyOverview] = useState<any>(null)
  const [loyaltyCustomers, setLoyaltyCustomers] = useState<LoyaltyAccount[]>([])
  const [loyaltySettings, setLoyaltySettings] = useState<LoyaltySettings | null>(null)
  const [walletRecharges, setWalletRecharges] = useState<RechargeRequest[]>([])
  const [walletAccounts, setWalletAccounts] = useState<WalletAccount[]>([])
  const [walletPage, setWalletPage] = useState(1)
  const [walletSearch, setWalletSearch] = useState('')
  const [walletStatusFilter, setWalletStatusFilter] = useState('')
  const [settings, setSettings] = useState<any>(null)
  const [blogArticles, setBlogArticles] = useState<any[]>([])
  const [blogForm, setBlogForm] = useState({
    id: 0,
    title: '',
    slug: '',
    short_description: '',
    featured_image: '',
    featured_image_alt: '',
    content: '',
    category: 'Recipes',
    status: 'draft',
    meta_title: '',
    meta_description: '',
    scheduled_at: '',
    gallery: [] as string[],
  })

  // Form states
  const [showProductForm, setShowProductForm] = useState(false)
  const [editingProduct, setEditingProduct] = useState<Product | null>(null)
  const [productForm, setProductForm] = useState(initialProductForm())
  const [showCategoryForm, setShowCategoryForm] = useState(false)
  const [editingCategory, setEditingCategory] = useState<any>(null)
  const [categoryForm, setCategoryForm] = useState(initialCategoryForm())
  const [showPromoForm, setShowPromoForm] = useState(false)
  const [editingPromo, setEditingPromo] = useState<any>(null)
  const [promoForm, setPromoForm] = useState(initialPromoForm())
  const [showHeroForm, setShowHeroForm] = useState(false)
  const [editingHero, setEditingHero] = useState<any>(null)
  const [heroForm, setHeroForm] = useState(initialHeroForm())
  const [showDealForm, setShowDealForm] = useState(false)
  const [editingDeal, setEditingDeal] = useState<any>(null)
  const [dealForm, setDealForm] = useState(initialDealForm())
  const [loyaltyPage, setLoyaltyPage] = useState(1)
  const [loyaltySearch, setLoyaltySearch] = useState('')
  const [loyaltyAdjust, setLoyaltyAdjust] = useState({ accountId: 0, points: 0, reason: '', type: 'adjustment' })
  const [showLoyaltyAdjust, setShowLoyaltyAdjust] = useState(false)

  const token = localStorage.getItem('pazuri-admin-token')

  function initialProductForm() {
    return {
      name: '', description: '', specifications: '', category: 'Fish Butchery',
      selling_price: 0, cost_price: 0, unit: 'per kg', image_url: '',
      stock_quantity: 0, minimum_stock: 0, is_available: true,
      featured: false, status: 'Active', discount_price: '', serving_sizes: [] as string[],
    }
  }

  function initialPromoForm() {
    return {
      title: '', description: '', image_url: '', badge: 'PROMOTION',
      discount_type: 'percentage', discount_value: 0,
      product_ids: [] as number[], category_ids: [] as number[],
      original_price: 0, promo_price: 0,
      start_date: '', end_date: '',
      is_active: true, is_featured: false, display_order: 0,
      cta_label: 'View Offer', cta_url: '#shop',
    }
  }

  function initialHeroForm() {
    return {
      title: 'FRESH CATCH, DELIVERED EVERY DAY.', subtitle: 'FRESH FROM LAKE VICTORIA',
      description: '', cta_label: '', cta_url: '',
      image_url: '', sort_order: 0, is_published: true,
    }
  }

  function initialDealForm() {
    return {
      title: '', description: '', image_url: '', deal_type: 'bundle',
      original_price: 0, deal_price: 0, discount_info: '',
      product_ids: [] as number[],
      start_date: '', end_date: '',
      is_active: true, is_featured: false, display_order: 0,
    }
  }

  function initialCategoryForm() {
    return {
      name: '', image_url: '', display_order: 0, is_active: true, show_on_homepage: true,
    }
  }

  const handleLogout = () => {
    localStorage.removeItem('pazuri-admin-token')
    navigate('/admin/login')
  }

  const handlePromoProductIdsChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setPromoForm(prev => ({ ...prev, product_ids: e.target.value.split(',').map(s => parseInt(s.trim())).filter(Boolean) }))
  }

  const handlePromoCategoryIdsChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setPromoForm(prev => ({ ...prev, category_ids: e.target.value.split(',').map(s => parseInt(s.trim())).filter(Boolean) }))
  }

  const handleDealProductIdsChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setDealForm(prev => ({ ...prev, product_ids: e.target.value.split(',').map(s => parseInt(s.trim())).filter(Boolean) }))
  }

  const handleProductServingSizesChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setProductForm(prev => ({ ...prev, serving_sizes: e.target.value.split('\n').filter(Boolean) }))
  }

  // Load data for active tab
  useEffect(() => {
    if (!token) return
    const loadData = async () => {
      setLoading(true)
      setError('')
      try {
        switch (activeTab) {
          case 'overview':
            await loadOverview()
            break
          case 'products':
            await loadProducts()
            break
          case 'categories':
            await loadCategories()
            break
          case 'offers':
            await loadPromotions()
            break
          case 'hero':
            await loadHero()
            break
          case 'deals':
            await loadDeals()
            break
          case 'orders':
            await loadOrders()
            break
          case 'blog':
            await loadBlog()
            break
          case 'loyalty':
            await loadLoyaltyOverview()
            await loadLoyaltyCustomers()
            await loadLoyaltySettings()
            break
          case 'wallet':
            await loadWalletRecharges()
            break
          case 'settings':
            await loadSettings()
            break
        }
      } catch (err) {
        if (isUnauthorizedError(err)) {
          handleUnauthorizedError(navigate)
          return
        }
        setError(err instanceof Error ? err.message : 'Failed to load data')
      } finally {
        setLoading(false)
      }
    }
    loadData()
  }, [activeTab, token, loyaltyPage, loyaltySearch, walletPage, walletSearch, walletStatusFilter])

  async function loadOverview() {
    const [ordersRes, productsRes, loyaltyRes] = await Promise.allSettled([
      adminApi.orders.list(token!),
      adminApi.products.list(token!),
      adminApi.loyalty.overview(token!),
    ])
    const completedOrders = ordersRes.status === 'fulfilled' ? ordersRes.value.orders.filter(o => !['CANCELLED', 'PENDING_CONFIRMATION', 'PENDING'].includes(o.order_status)) : []
    const today = new Date()
    today.setHours(0,0,0,0)
    const todayOrders = completedOrders.filter(o => new Date(o.created_at) >= today)
    const lowStockProducts = productsRes.status === 'fulfilled' ? productsRes.value.products.filter(p => p.stock_quantity <= p.minimum_stock && p.is_available) : []
    const activePromos = promotions.length > 0 ? promotions.filter(p => p.is_active && p.is_currently_active) : []
    setOverview({
      totalSales: completedOrders.reduce((sum, o) => sum + o.total, 0),
      todaySales: todayOrders.reduce((sum, o) => sum + o.total, 0),
      totalOrders: completedOrders.length,
      todayOrders: todayOrders.length,
      pendingOrders: ordersRes.status === 'fulfilled' ? ordersRes.value.orders.filter(o => o.order_status === 'PENDING_CONFIRMATION').length : 0,
      completedOrders: completedOrders.length,
      cancelledOrders: ordersRes.status === 'fulfilled' ? ordersRes.value.orders.filter(o => o.order_status === 'CANCELLED').length : 0,
      totalProducts: productsRes.status === 'fulfilled' ? productsRes.value.products.length : 0,
      lowStockProducts: lowStockProducts.length,
      activeOffers: activePromos.length,
      loyalty: loyaltyRes.status === 'fulfilled' ? loyaltyRes.value.overview : null,
    })
  }

  async function loadProducts() {
    const res = await adminApi.products.list(token!)
    setProducts(res.products)
  }

  async function loadPromotions() {
    const res = await adminApi.promotions.list(token!)
    setPromotions(res.promotions)
  }

  async function loadHero() {
    const res = await adminApi.hero.list(token!)
    setHeroSlides(res.slides)
  }

  async function loadDeals() {
    const res = await publicApi.deals.list()
    setDeals(res.deals || [])
  }

  async function loadOrders() {
    const res = await adminApi.orders.adminList(token!)
    setOrders(res.orders)
  }

  async function loadLoyaltyOverview() {
    const res = await adminApi.loyalty.overview(token!)
    setLoyaltyOverview(res.overview)
  }

  async function loadLoyaltyCustomers() {
    const res = await adminApi.loyalty.customers(token!, { page: loyaltyPage, per_page: 20, search: loyaltySearch })
    setLoyaltyCustomers(res.customers)
  }

  async function loadLoyaltySettings() {
    const res = await adminApi.loyalty.settings.get(token!)
    setLoyaltySettings(res.settings)
  }

  async function loadSettings() {
    const res = await adminApi.settings.get(token!)
    setSettings(res.settings)
  }

  async function loadBlog() {
    const res = await adminApi.blog.list(token!)
    setBlogArticles(res.articles)
  }

  function resetBlogForm() {
    setBlogForm({ id: 0, title: '', slug: '', short_description: '', featured_image: '', featured_image_alt: '', content: '', category: 'Recipes', status: 'draft', meta_title: '', meta_description: '', scheduled_at: '', gallery: [] })
  }

  function editBlog(article: any) {
    setBlogForm({
      id: article.id,
      title: article.title || '',
      slug: article.slug || '',
      short_description: article.short_description || '',
      featured_image: article.featured_image || '',
      featured_image_alt: article.featured_image_alt || '',
      content: article.content || '',
      category: article.category || 'Recipes',
      status: article.status || 'draft',
      meta_title: article.meta_title || '',
      meta_description: article.meta_description || '',
      scheduled_at: article.scheduled_at ? article.scheduled_at.slice(0, 16) : '',
      gallery: Array.isArray(article.gallery) ? article.gallery : [],
    })
  }

  async function saveBlog(status: 'draft' | 'published' | 'scheduled') {
    if (!blogForm.title.trim()) {
      setError('Article title is required')
      return
    }
    if (status === 'scheduled' && !blogForm.scheduled_at) {
      setError('Choose a scheduled publication date')
      return
    }
    const data = { ...blogForm, status, id: undefined }
    if (blogForm.id) await adminApi.blog.update(token!, blogForm.id, data)
    else await adminApi.blog.create(token!, data)
    resetBlogForm()
    await loadBlog()
  }

  async function deleteBlog(id: number) {
    if (!window.confirm('Delete this article?')) return
    await adminApi.blog.delete(token!, id)
    await loadBlog()
  }

  async function uploadBlogImage(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    if (!file) return
    try {
      const uploaded = await adminApi.blog.upload(token!, file)
      setBlogForm((current) => ({
        ...current,
        featured_image: uploaded.url,
      }))
    } catch (uploadError) {
      setError(uploadError instanceof Error ? uploadError.message : 'Image upload failed')
    } finally {
      event.target.value = ''
    }

    async function uploadInlineBlogImage(event: React.ChangeEvent<HTMLInputElement>) {
      const file = event.target.files?.[0]
      if (!file) return
      try {
        const uploaded = await adminApi.blog.upload(token!, file)
        setBlogForm((current) => ({
          ...current,
          gallery: [...current.gallery, uploaded.url],
          content: `${current.content}<figure><img src="${uploaded.url}" alt="" /><figcaption>Image caption</figcaption></figure>`,
        }))
      } catch (uploadError) {
        setError(uploadError instanceof Error ? uploadError.message : 'Image upload failed')
      } finally {
        event.target.value = ''
      }
    }
  }

  async function loadCategories() {
    const res = await adminApi.categories.list(token!)
    setCategories(res.categories)
  }

  async function loadWalletRecharges() {
    const res = await adminApi.wallet.listRecharges(token!, { page: walletPage, per_page: 20, status: walletStatusFilter, search: walletSearch })
    setWalletRecharges(res.recharges)
  }

  // Product CRUD
  const handleProductSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      if (editingProduct) {
        await adminApi.products.update(token!, editingProduct.id, productForm)
      } else {
        await adminApi.products.create(token!, productForm)
      }
      setShowProductForm(false)
      setEditingProduct(null)
      setProductForm(initialProductForm())
      await loadProducts()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to save product')
    }
  }

  const handleDeleteProduct = async (id: number) => {
    if (!window.confirm('Delete this product?')) return
    try {
      await adminApi.products.delete(token!, id)
      await loadProducts()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to delete product')
    }
  }

  const editProduct = (product: Product) => {
    setEditingProduct(product)
    setProductForm({
      name: product.name,
      description: product.description,
      specifications: product.specifications || '',
      category: product.category,
      selling_price: product.selling_price,
      cost_price: product.cost_price || 0,
      unit: product.unit,
      image_url: product.image_url || '',
      stock_quantity: product.stock_quantity || 0,
      minimum_stock: product.minimum_stock || 0,
      is_available: product.is_available,
      featured: product.featured,
      status: product.status || 'Active',
      discount_price: product.discount_price || '',
      serving_sizes: product.serving_sizes ? JSON.parse(product.serving_sizes) : [],
    })
    setShowProductForm(true)
  }

  // Category CRUD
  const handleCategorySubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      if (editingCategory) {
        await adminApi.categories.update(token!, editingCategory.id, categoryForm)
      } else {
        await adminApi.categories.create(token!, categoryForm)
      }
      setShowCategoryForm(false)
      setEditingCategory(null)
      setCategoryForm(initialCategoryForm())
      await loadCategories()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to save category')
    }
  }

  const handleDeleteCategory = async (id: number) => {
    if (!window.confirm('Delete this category?')) return
    try {
      await adminApi.categories.delete(token!, id)
      await loadCategories()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to delete category')
    }
  }

  const editCategory = (category: any) => {
    setEditingCategory(category)
    setCategoryForm({
      name: category.name,
      image_url: category.image_url || '',
      display_order: category.display_order || 0,
      is_active: category.is_active,
      show_on_homepage: category.show_on_homepage,
    })
    setShowCategoryForm(true)
  }

  // Promo CRUD
  const handlePromoSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      const data = { ...promoForm, product_ids: JSON.stringify(promoForm.product_ids), category_ids: JSON.stringify(promoForm.category_ids) }
      if (editingPromo) {
        await adminApi.promotions.update(token!, editingPromo.id, data)
      } else {
        await adminApi.promotions.create(token!, data)
      }
      setShowPromoForm(false)
      setEditingPromo(null)
      setPromoForm(initialPromoForm())
      await loadPromotions()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to save promotion')
    }
  }

  const handleDeletePromo = async (id: number) => {
    if (!window.confirm('Delete this promotion?')) return
    try {
      await adminApi.promotions.delete(token!, id)
      await loadPromotions()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to delete promotion')
    }
  }

  const editPromo = (promo: any) => {
    setEditingPromo(promo)
    setPromoForm({
      title: promo.title,
      description: promo.description || '',
      image_url: promo.image_url || '',
      badge: promo.badge || 'PROMOTION',
      discount_type: promo.discount_type || 'percentage',
      discount_value: promo.discount_value || 0,
      product_ids: promo.product_ids ? JSON.parse(promo.product_ids) : [],
      category_ids: promo.category_ids ? JSON.parse(promo.category_ids) : [],
      original_price: promo.original_price || 0,
      promo_price: promo.promo_price || 0,
      start_date: promo.start_date ? promo.start_date.split('T')[0] : '',
      end_date: promo.end_date ? promo.end_date.split('T')[0] : '',
      is_active: promo.is_active,
      is_featured: promo.is_featured,
      display_order: promo.display_order || 0,
      cta_label: promo.cta_label || 'View Offer',
      cta_url: promo.cta_url || '#shop',
    })
    setShowPromoForm(true)
  }

  // Hero CRUD
  const handleHeroSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      if (editingHero) {
        await adminApi.hero.update(token!, editingHero.id, heroForm)
      } else {
        await adminApi.hero.create(token!, heroForm)
      }
      setShowHeroForm(false)
      setEditingHero(null)
      setHeroForm(initialHeroForm())
      await loadHero()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to save hero slide')
    }
  }

  const handleDeleteHero = async (id: number) => {
    if (!window.confirm('Delete this hero slide?')) return
    try {
      await adminApi.hero.delete(token!, id)
      await loadHero()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to delete hero slide')
    }
  }

  const editHero = (slide: any) => {
    setEditingHero(slide)
    setHeroForm({
      title: slide.title,
      subtitle: slide.subtitle,
      description: slide.description || '',
      cta_label: slide.cta_label || '',
      cta_url: slide.cta_url || '',
      image_url: slide.image_url || '',
      sort_order: slide.sort_order || 0,
      is_published: slide.is_published,
    })
    setShowHeroForm(true)
  }

  // Deal CRUD
  const handleDealSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      const data = { ...dealForm, product_ids: JSON.stringify(dealForm.product_ids) }
      if (editingDeal) {
        await adminApi.deals.update(token!, editingDeal.id, data)
      } else {
        await adminApi.deals.create(token!, data)
      }
      setShowDealForm(false)
      setEditingDeal(null)
      setDealForm(initialDealForm())
      await loadDeals()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to save deal')
    }
  }

  const handleDeleteDeal = async (id: number) => {
    if (!window.confirm('Delete this deal?')) return
    try {
      await adminApi.deals.delete(token!, id)
      await loadDeals()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to delete deal')
    }
  }

  const editDeal = (deal: any) => {
    setEditingDeal(deal)
    setDealForm({
      title: deal.title,
      description: deal.description || '',
      image_url: deal.image_url || '',
      deal_type: deal.deal_type || 'bundle',
      original_price: deal.original_price || 0,
      deal_price: deal.deal_price || 0,
      discount_info: deal.discount_info || '',
      product_ids: deal.product_ids ? JSON.parse(deal.product_ids) : [],
      start_date: deal.start_date ? deal.start_date.split('T')[0] : '',
      end_date: deal.end_date ? deal.end_date.split('T')[0] : '',
      is_active: deal.is_active,
      is_featured: deal.is_featured,
      display_order: deal.display_order || 0,
    })
    setShowDealForm(true)
  }

  // Order status update
  const updateOrderStatus = async (orderId: number, status: string) => {
    try {
      await adminApi.orders.updateStatus(token!, orderId, status)
      await loadOrders()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to update order')
    }
  }

  // Loyalty adjust
  const handleLoyaltyAdjust = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      await adminApi.loyalty.adjust(token!, loyaltyAdjust.accountId, loyaltyAdjust.points, loyaltyAdjust.reason, loyaltyAdjust.type)
      setShowLoyaltyAdjust(false)
      setLoyaltyAdjust({ accountId: 0, points: 0, reason: '', type: 'adjustment' })
      await loadLoyaltyCustomers()
      await loadLoyaltyOverview()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to adjust points')
    }
  }

  const openLoyaltyAdjust = (account: LoyaltyAccount) => {
    setLoyaltyAdjust({ accountId: account.id, points: 0, reason: '', type: 'adjustment' })
    setShowLoyaltyAdjust(true)
  }

  // Wallet recharge handlers
  const handleApproveRecharge = async (recharge: RechargeRequest) => {
    try {
      await adminApi.wallet.approveRecharge(token!, recharge.id)
      await loadWalletRecharges()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to approve recharge')
    }
  }

  const handleRejectRecharge = async (recharge: RechargeRequest) => {
    if (!window.confirm('Reject this recharge request?')) return
    try {
      await adminApi.wallet.rejectRecharge(token!, recharge.id)
      await loadWalletRecharges()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to reject recharge')
    }
  }

  // Loyalty settings
  const handleLoyaltySettingsSave = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      await adminApi.loyalty.settings.update(token!, loyaltySettings!)
      await loadLoyaltySettings()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to save settings')
    }
  }

  // Settings save
  const handleSettingsSave = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      await adminApi.settings.update(token!, settings)
      await loadSettings()
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Failed to save settings')
    }
  }

  const uploadImage = async (file: File) => {
    return adminApi.uploads.upload(token!, file)
  }

  const handleImageUpload = async (setter: (url: string) => void, file: File) => {
    try {
      const url = await uploadImage(file)
      setter(url)
    } catch (err) {
      if (isUnauthorizedError(err)) {
        handleUnauthorizedError(navigate)
        return
      }
      setError(err instanceof Error ? err.message : 'Upload failed')
    }
  }

  if (!token) {
    return null
  }

  const currentTab = TABS.find(t => t.id === activeTab)

  return (
    <div className="admin-shell">
      {/* Mobile drawer overlay */}
      <div 
        className={`admin-drawer-overlay ${sidebarOpen ? 'open' : ''}`}
        onClick={() => setSidebarOpen(false)}
        aria-hidden="true"
      />
      
      <aside className={`admin-sidebar ${sidebarOpen ? 'drawer-open' : ''}`}>
        <div className="admin-brand-block">
          <Link to="/" className="brand-block">
            <PazuriBrand iconSize={48} />
            <span className="horizontal-brand-copy">
              <strong>Pazuri Fish</strong>
              <small>Admin Dashboard</small>
            </span>
          </Link>
        </div>
        <nav className="sidebar-nav" aria-label="Admin navigation">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={`sidebar-link ${activeTab === tab.id ? 'active' : ''}`}
              onClick={() => { setActiveTab(tab.id); setSidebarOpen(false); }}
            >
              <tab.icon size={20} />
              <span>{tab.label}</span>
            </button>
          ))}
          <button type="button" className="sidebar-link logout-link" onClick={handleLogout}>
            <LogOut size={20} />
            <span>Logout</span>
          </button>
        </nav>
      </aside>

      <div className="admin-main">
        <header className="admin-topbar">
          <button 
            type="button" 
            className="admin-menu-button" 
            onClick={() => setSidebarOpen(!sidebarOpen)}
            aria-label={sidebarOpen ? 'Close navigation' : 'Open navigation'}
            aria-expanded={sidebarOpen}
          >
            <Menu size={20} />
          </button>
          <div className="admin-topbar-left">
            <span className="admin-topbar-kicker">Dashboard</span>
            <h1 className="admin-topbar-title">{currentTab?.label}</h1>
          </div>
          <div className="admin-topbar-actions">
            <Button variant="ghost" size="sm" onClick={handleLogout}>
              <LogOut size={18} />
            </Button>
          </div>
        </header>

        <main className="admin-content">
          {error && (
            <div className="alert alert-error" role="alert">
              <AlertCircle size={20} />
              <span>{error}</span>
              <button type="button" onClick={() => setError('')}>
                <X size={18} />
              </button>
            </div>
          )}

          {loading ? (
            <LoadingState message="Loading…" size="lg" />
          ) : (
            <>
              {/* Overview Tab */}
              {activeTab === 'overview' && overview && (
                <div>
                  <PageHeader
                    title="Dashboard Overview"
                    subtitle="Track your store's performance at a glance"
                    kicker="Overview"
                    actions={
                      <Button variant="secondary" onClick={loadOverview} loading={loading}>
                        <RefreshCw size={18} /> Refresh
                      </Button>
                    }
                  />
                  <div className="admin-grid">
                    <StatCard label="Total Sales" value={formatKsh(overview.totalSales)} />
                    <StatCard label="Today's Sales" value={formatKsh(overview.todaySales)} />
                    <StatCard label="Total Orders" value={overview.totalOrders.toLocaleString()} />
                    <StatCard label="Today's Orders" value={overview.todayOrders.toLocaleString()} />
                    <StatCard label="Pending Orders" value={overview.pendingOrders.toLocaleString()} variant="warning" />
                    <StatCard label="Completed Orders" value={overview.completedOrders.toLocaleString()} variant="success" />
                    <StatCard label="Cancelled Orders" value={overview.cancelledOrders.toLocaleString()} variant="error" />
                    <StatCard label="Total Products" value={overview.totalProducts.toLocaleString()} />
                    <StatCard label="Low Stock Products" value={overview.lowStockProducts.toLocaleString()} variant="warning" />
                    <StatCard label="Active Offers" value={overview.activeOffers.toLocaleString()} />
                    <StatCard label="Loyalty Customers" value={overview.loyalty?.total_accounts?.toLocaleString() || 0} />
                    <StatCard label="Outstanding Points" value={overview.loyalty?.outstanding_points?.toLocaleString() || 0} />
                  </div>
                </div>
              )}

              {/* Products Tab */}
              {activeTab === 'products' && (
                <div>
                  <PageHeader
                    title="Products"
                    subtitle="Manage your product catalog"
                    kicker="Products"
                    actions={
                      <Button variant="primary" onClick={() => { setEditingProduct(null); setProductForm(initialProductForm()); setShowProductForm(true); }}>
                        <Plus size={18} /> Add Product
                      </Button>
                    }
                  />
                  <ProductTable products={products} onEdit={editProduct} onDelete={handleDeleteProduct} loading={loading} />
                </div>
              )}

              {/* Categories Tab */}
              {activeTab === 'categories' && (
                <div>
                  <PageHeader
                    title="Category Management"
                    subtitle="Manage category images and display settings"
                    kicker="Categories"
                    actions={
                      <Button variant="primary" onClick={() => { setEditingCategory(null); setCategoryForm(initialCategoryForm()); setShowCategoryForm(true); }}>
                        <Plus size={18} /> Add Category
                      </Button>
                    }
                  />
                  <CategoriesGrid categories={categories} onEdit={editCategory} onDelete={handleDeleteCategory} loading={loading} />
                </div>
              )}

              {/* Offers/Promotions Tab */}
              {activeTab === 'offers' && (
                <div>
                  <PageHeader
                    title="Promotions"
                    subtitle="Create and manage promotional offers"
                    kicker="Offers"
                    actions={
                      <Button variant="primary" onClick={() => { setEditingPromo(null); setPromoForm(initialPromoForm()); setShowPromoForm(true); }}>
                        <Plus size={18} /> Create Promotion
                      </Button>
                    }
                  />
                  <PromotionsTable promotions={promotions} onEdit={editPromo} onDelete={handleDeletePromo} loading={loading} />
                </div>
              )}

              {/* Hero Section Tab */}
              {activeTab === 'hero' && (
                <div>
                  <PageHeader
                    title="Hero Slides"
                    subtitle="Manage homepage hero carousel slides"
                    kicker="Hero Section"
                    actions={
                      <Button variant="primary" onClick={() => { setEditingHero(null); setHeroForm(initialHeroForm()); setShowHeroForm(true); }}>
                        <Plus size={18} /> Add Slide
                      </Button>
                    }
                  />
                  <HeroGrid slides={heroSlides} onEdit={editHero} onDelete={handleDeleteHero} loading={loading} />
                </div>
              )}

              {/* Deals Tab */}
              {activeTab === 'deals' && (
                <div>
                  <PageHeader
                    title="Deals of the Week"
                    subtitle="Manage weekly deal offers"
                    kicker="Deals"
                    actions={
                      <Button variant="primary" onClick={() => { setEditingDeal(null); setDealForm(initialDealForm()); setShowDealForm(true); }}>
                        <Plus size={18} /> Add Deal
                      </Button>
                    }
                  />
                  <DealsTable deals={deals} onEdit={editDeal} onDelete={handleDeleteDeal} loading={loading} />
                </div>
              )}

              {/* Orders Tab */}
              {activeTab === 'orders' && (
                <div>
                  <PageHeader
                    title="Orders"
                    subtitle="View and manage customer orders"
                    kicker="Orders"
                  />
                  <OrdersTable orders={orders} onStatusChange={updateOrderStatus} loading={loading} />
                </div>
              )}

              {activeTab === 'blog' && (
                <div>
                  <PageHeader title="Blog Management" subtitle="Create and publish seafood education" kicker="Blog" />
                  <div className="admin-grid" style={{ gridTemplateColumns: 'minmax(280px, 1fr) minmax(320px, 1.4fr)' }}>
                    <Card>
                      <h3 style={{ marginBottom: '16px' }}>Articles</h3>
                      {blogArticles.map((article) => (
                        <div key={article.id} className="blog-admin-row">
                          <button type="button" onClick={() => editBlog(article)}>
                            <strong>{article.title}</strong>
                            <span>{article.status} · {article.category}</span>
                          </button>
                          <Button variant="ghost" size="sm" onClick={() => deleteBlog(article.id)} aria-label={`Delete ${article.title}`}><Trash2 size={16} /></Button>
                        </div>
                      ))}
                      {blogArticles.length === 0 && <EmptyState title="No articles yet" description="Create the first article." />}
                    </Card>
                    <Card>
                      <h3 style={{ marginBottom: '16px' }}>{blogForm.id ? 'Edit article' : 'Create article'}</h3>
                      <div className="grid gap-4">
                        <Input label="Article title" value={blogForm.title} onChange={(event) => setBlogForm((current) => ({ ...current, title: event.target.value }))} />
                        <Input label="Slug" value={blogForm.slug} onChange={(event) => setBlogForm((current) => ({ ...current, slug: event.target.value }))} />
                        <Textarea label="Short description" value={blogForm.short_description} onChange={(event) => setBlogForm((current) => ({ ...current, short_description: event.target.value }))} />
                        <Input label="Featured image URL" value={blogForm.featured_image} onChange={(event) => setBlogForm((current) => ({ ...current, featured_image: event.target.value }))} />
                        <Input label="Upload featured image" type="file" accept="image/jpeg,image/png,image/webp,image/gif" onChange={uploadBlogImage} />
                        {blogForm.featured_image && <img src={blogForm.featured_image} alt="Featured image preview" style={{ width: '100%', maxHeight: '220px', objectFit: 'cover', borderRadius: '12px' }} />}
                        <Input label="Featured image alt text" value={blogForm.featured_image_alt} onChange={(event) => setBlogForm((current) => ({ ...current, featured_image_alt: event.target.value }))} />
                        <Select label="Category" value={blogForm.category} onChange={(event) => setBlogForm((current) => ({ ...current, category: event.target.value }))}>
                          <option>Recipes</option><option>Fish Benefits</option><option>Cooking Guides</option><option>Seafood Education</option><option>Product Guides</option><option>News and Updates</option>
                        </Select>
                        <div className="blog-editor-toolbar" aria-label="Article formatting">
                          <Button type="button" size="sm" variant="secondary" onClick={() => setBlogForm((current) => ({ ...current, content: `${current.content}<h2>Heading</h2>` }))}>H2</Button>
                          <Button type="button" size="sm" variant="secondary" onClick={() => setBlogForm((current) => ({ ...current, content: `${current.content}<strong>Bold text</strong>` }))}>Bold</Button>
                          <Button type="button" size="sm" variant="secondary" onClick={() => setBlogForm((current) => ({ ...current, content: `${current.content}<em>Italic text</em>` }))}>Italic</Button>
                          <Button type="button" size="sm" variant="secondary" onClick={() => setBlogForm((current) => ({ ...current, content: `${current.content}<ul><li>List item</li></ul>` }))}>List</Button>
                          <Button type="button" size="sm" variant="secondary" onClick={() => setBlogForm((current) => ({ ...current, content: `${current.content}<blockquote>Quote</blockquote>` }))}>Quote</Button>
                          <Button type="button" size="sm" variant="secondary" onClick={() => setBlogForm((current) => ({ ...current, content: `${current.content}<table><tbody><tr><th>Item</th><th>Value</th></tr></tbody></table>` }))}>Table</Button>
                        </div>
                        <Textarea label="Article content (HTML)" value={blogForm.content} onChange={(event) => setBlogForm((current) => ({ ...current, content: event.target.value }))} rows={12} />
                        <Input label="Upload inline image" type="file" accept="image/jpeg,image/png,image/webp,image/gif" onChange={uploadInlineBlogImage} />
                        <Input label="Meta title" value={blogForm.meta_title} onChange={(event) => setBlogForm((current) => ({ ...current, meta_title: event.target.value }))} />
                        <Textarea label="Meta description" value={blogForm.meta_description} onChange={(event) => setBlogForm((current) => ({ ...current, meta_description: event.target.value }))} />
                        <Input label="Schedule publication" type="datetime-local" value={blogForm.scheduled_at} onChange={(event) => setBlogForm((current) => ({ ...current, scheduled_at: event.target.value }))} />
                        <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
                          <Button variant="secondary" onClick={() => saveBlog('draft')}><Download size={16} /> Save draft</Button>
                          <Button variant="primary" onClick={() => saveBlog('published')}><Upload size={16} /> Publish</Button>
                          <Button variant="outline" onClick={() => saveBlog('scheduled')}><Calendar size={16} /> Schedule</Button>
                          {blogForm.id > 0 && <Button variant="ghost" onClick={resetBlogForm}>Cancel</Button>}
                        </div>
                      </div>
                    </Card>
                  </div>
                </div>
              )}

              {/* Loyalty Tab */}
              {activeTab === 'loyalty' && (
                <div>
                  {loyaltyOverview && (
                    <div className="admin-grid mb-6">
                      <StatCard label="Enrolled Customers" value={loyaltyOverview.total_accounts.toLocaleString()} />
                      <StatCard label="Points Issued" value={loyaltyOverview.total_points_issued.toLocaleString()} />
                      <StatCard label="Points Redeemed" value={loyaltyOverview.total_points_redeemed.toLocaleString()} />
                      <StatCard label="Outstanding Points" value={loyaltyOverview.outstanding_points.toLocaleString()} />
                    </div>
                  )}
                  <PageHeader
                    title="Loyalty Customers"
                    subtitle="Manage customer loyalty accounts and points"
                    kicker="Loyalty"
                    actions={
                      <div className="flex gap-2 flex-wrap">
                        <Input
                          type="text"
                          placeholder="Search customers..."
                          value={loyaltySearch}
                          onChange={(e) => { setLoyaltySearch(e.target.value); setLoyaltyPage(1); }}
                          size="sm"
                          style={{ width: '280px' }}
                        />
                        <Button variant="primary" onClick={() => { setLoyaltyAdjust({ accountId: 0, points: 0, reason: '', type: 'adjustment' }); setShowLoyaltyAdjust(true); }}>
                          <Gift size={18} /> Adjust Points
                        </Button>
                      </div>
                    }
                  />
                  <LoyaltyTable customers={loyaltyCustomers} onAdjust={openLoyaltyAdjust} loading={loading} />
                  {loyaltyCustomers.length > 20 && (
                    <div className="flex justify-center gap-2 mt-6">
                      <Button variant="secondary" size="sm" disabled={loyaltyPage === 1} onClick={() => setLoyaltyPage(p => p - 1)}><ChevronLeft size={18} /></Button>
                      <span className="flex items-center text-tertiary">Page {loyaltyPage}</span>
                      <Button variant="secondary" size="sm" onClick={() => setLoyaltyPage(p => p + 1)}><ChevronRight size={18} /></Button>
                    </div>
                  )}

                  {loyaltySettings && (
                    <Section className="mt-8">
                      <PageHeader title="Loyalty Settings" subtitle="Configure loyalty program parameters" kicker="Settings" />
                      <form onSubmit={handleLoyaltySettingsSave} className="grid grid-cols-1 md:grid-cols-2 gap-4 max-w-3xl">
                        {Object.entries(LoyaltySettings.DEFAULTS).map(([key, defaultVal]) => (
                          <div key={key} className="form-group">
                            <label className="form-label">{key.replace(/_/g, ' ')}</label>
                            <input type="text" className="form-input form-input-md" value={loyaltySettings[key as keyof LoyaltySettings] || defaultVal} onChange={(e) => setLoyaltySettings({ ...loyaltySettings!, [key]: e.target.value })} />
                          </div>
                        ))}
                        <Button type="submit" className="col-span-1 md:col-span-2">Save Settings</Button>
                      </form>
                    </Section>
                  )}
                </div>
              )}

              {/* Wallet & Recharge Tab */}
              {activeTab === 'wallet' && (
                <div>
                  <PageHeader
                    title="Wallet & Recharge Management"
                    subtitle="View and manage customer recharge requests and wallet balances"
                    kicker="Wallet"
                    actions={
                      <div className="flex gap-2 flex-wrap">
                        <Input
                          type="text"
                          placeholder="Search customers..."
                          value={walletSearch}
                          onChange={(e) => { setWalletSearch(e.target.value); setWalletPage(1); }}
                          size="sm"
                          style={{ width: '280px' }}
                        />
                        <Select
                          value={walletStatusFilter}
                          onChange={(e) => { setWalletStatusFilter(e.target.value); setWalletPage(1); }}
                          size="sm"
                          options={[
                            { value: '', label: 'All Status' },
                            { value: 'pending', label: 'Pending' },
                            { value: 'approved', label: 'Approved' },
                            { value: 'rejected', label: 'Rejected' },
                          ]}
                        />
                      </div>
                    }
                  />
                  <WalletRechargesTable recharges={walletRecharges} onApprove={handleApproveRecharge} onReject={handleRejectRecharge} loading={loading} />
                  {walletRecharges.length > 20 && (
                    <div className="flex justify-center gap-2 mt-6">
                      <Button variant="secondary" size="sm" disabled={walletPage === 1} onClick={() => setWalletPage(p => p - 1)}><ChevronLeft size={18} /></Button>
                      <span className="flex items-center text-tertiary">Page {walletPage}</span>
                      <Button variant="secondary" size="sm" onClick={() => setWalletPage(p => p + 1)}><ChevronRight size={18} /></Button>
                    </div>
                  )}
                </div>
              )}

              {/* Settings Tab */}
              {activeTab === 'settings' && settings && (
                <div>
                  <PageHeader
                    title="General Settings"
                    subtitle="Configure application settings"
                    kicker="Settings"
                  />
                  <form onSubmit={handleSettingsSave} className="grid grid-cols-1 md:grid-cols-2 gap-4 max-w-4xl">
                    {Object.entries(settings).map(([key, value]) => (
                      <div key={key} className="form-group">
                        <label className="form-label">{key.replace(/_/g, ' ')}</label>
                        <input type="text" className="form-input form-input-md" value={value} onChange={(e) => setSettings({ ...settings, [key]: e.target.value })} />
                      </div>
                    ))}
                    <Button type="submit" className="col-span-1 md:col-span-2">Save Settings</Button>
                  </form>
                </div>
              )}
            </>
          )}

          {/* Product Form Modal */}
          <Modal isOpen={showProductForm} onClose={() => { setShowProductForm(false); setEditingProduct(null); setProductForm(initialProductForm()); }} title={editingProduct ? 'Edit Product' : 'Add Product'} size="lg">
            <form onSubmit={handleProductSubmit} className="grid grid-cols-1 md:grid-cols-2 gap-4 p-2 max-h-[85vh] overflow-y-auto">
              <Input label="Product Name" value={productForm.name} onChange={(e) => setProductForm({...productForm, name: e.target.value})} required placeholder="Enter product name" />
              <Select label="Category" options={CATEGORIES.map(c => ({ value: c, label: c }))} value={productForm.category} onChange={(e) => setProductForm({...productForm, category: e.target.value})} />
              <Input label="Price (KES)" type="number" step="0.01" value={productForm.selling_price} onChange={(e) => setProductForm({...productForm, selling_price: parseFloat(e.target.value) || 0})} required placeholder="Enter price" />
              <div className="form-group md:col-span-2">
                <label className="form-label">Description</label>
                <Textarea rows={3} value={productForm.description} onChange={(e) => setProductForm({...productForm, description: e.target.value})} required placeholder="Enter product description" />
              </div>
              <div className="form-group md:col-span-2">
                <label className="form-label">Product Image</label>
                <div className="flex gap-2">
                  <Input value={productForm.image_url} onChange={(e) => setProductForm({...productForm, image_url: e.target.value})} className="flex-1" placeholder="Or paste image URL" />
                  <label className="btn btn-secondary">
                    <Upload size={18} />
                    <input type="file" accept="image/*" onChange={(e) => e.target.files?.[0] && handleImageUpload(url => setProductForm({...productForm, image_url: url}), e.target.files[0])} className="sr-only" />
                  </label>
                </div>
                {productForm.image_url && <img src={productForm.image_url} alt="Preview" className="mt-2 h-32 object-cover rounded-lg" />}
              </div>
              <div className="form-group md:col-span-2 flex flex-wrap gap-4">
                <label className="flex items-center gap-2"><input type="checkbox" checked={productForm.is_available} onChange={(e) => setProductForm({...productForm, is_available: e.target.checked})} /> Available</label>
                <label className="flex items-center gap-2"><input type="checkbox" checked={productForm.featured} onChange={(e) => setProductForm({...productForm, featured: e.target.checked})} /> Featured</label>
              </div>
              <div className="form-group md:col-span-2 flex justify-end gap-3 pt-4 border-t">
                <Button variant="secondary" type="button" onClick={() => { setShowProductForm(false); setEditingProduct(null); setProductForm(initialProductForm()); }}>Cancel</Button>
                <Button type="submit">{editingProduct ? 'Update' : 'Create'}</Button>
              </div>
            </form>
          </Modal>

          {/* Category Form Modal */}
          <Modal isOpen={showCategoryForm} onClose={() => { setShowCategoryForm(false); setEditingCategory(null); setCategoryForm(initialCategoryForm()); }} title={editingCategory ? 'Edit Category' : 'Add Category'} size="md">
            <form onSubmit={handleCategorySubmit} className="grid grid-cols-1 md:grid-cols-2 gap-4 p-2 max-h-[85vh] overflow-y-auto">
              <Input label="Category Name" value={categoryForm.name} onChange={(e) => setCategoryForm({...categoryForm, name: e.target.value})} required placeholder="Enter category name" />
              <Input label="Display Order" type="number" value={categoryForm.display_order} onChange={(e) => setCategoryForm({...categoryForm, display_order: parseInt(e.target.value) || 0})} placeholder="0" />
              <div className="form-group md:col-span-2">
                <label className="form-label">Category Image</label>
                <div className="flex gap-2">
                  <Input value={categoryForm.image_url} onChange={(e) => setCategoryForm({...categoryForm, image_url: e.target.value})} className="flex-1" placeholder="Paste image URL or upload" />
                  <label className="btn btn-secondary">
                    <Upload size={18} />
                    <input type="file" accept="image/*" onChange={(e) => e.target.files?.[0] && handleImageUpload(url => setCategoryForm({...categoryForm, image_url: url}), e.target.files[0])} className="sr-only" />
                  </label>
                </div>
                {categoryForm.image_url && <img src={categoryForm.image_url} alt="Preview" className="mt-2 h-32 object-cover rounded-lg" />}
              </div>
              <div className="form-group md:col-span-2 flex flex-wrap gap-4">
                <label className="flex items-center gap-2"><input type="checkbox" checked={categoryForm.is_active} onChange={(e) => setCategoryForm({...categoryForm, is_active: e.target.checked})} /> Active</label>
                <label className="flex items-center gap-2"><input type="checkbox" checked={categoryForm.show_on_homepage} onChange={(e) => setCategoryForm({...categoryForm, show_on_homepage: e.target.checked})} /> Show on Homepage</label>
              </div>
              <div className="form-group md:col-span-2 flex justify-end gap-3 pt-4 border-t">
                <Button variant="secondary" type="button" onClick={() => { setShowCategoryForm(false); setEditingCategory(null); setCategoryForm(initialCategoryForm()); }}>Cancel</Button>
                <Button type="submit">{editingCategory ? 'Update' : 'Create'}</Button>
              </div>
            </form>
          </Modal>

          {/* Promotion Form Modal */}
          <Modal isOpen={showPromoForm} onClose={() => { setShowPromoForm(false); setEditingPromo(null); setPromoForm(initialPromoForm()); }} title={editingPromo ? 'Edit Promotion' : 'Create Promotion'} size="lg">
            <form onSubmit={handlePromoSubmit} className="grid grid-cols-1 md:grid-cols-2 gap-4 p-2 max-h-[85vh] overflow-y-auto">
              <Input label="Title" value={promoForm.title} onChange={(e) => setPromoForm({...promoForm, title: e.target.value})} required />
              <Input label="Badge" value={promoForm.badge} onChange={(e) => setPromoForm({...promoForm, badge: e.target.value})} />
              <Select label="Discount Type" options={[
                { value: 'percentage', label: 'Percentage' },
                { value: 'fixed', label: 'Fixed Amount' },
              ]} value={promoForm.discount_type} onChange={(e) => setPromoForm({...promoForm, discount_type: e.target.value})} />
              <Input label="Discount Value" type="number" step="0.01" value={promoForm.discount_value} onChange={(e) => setPromoForm({...promoForm, discount_value: parseFloat(e.target.value) || 0})} />
              <div className="form-group md:col-span-2">
                <label className="form-label">Description</label>
                <Textarea rows={3} value={promoForm.description} onChange={(e) => setPromoForm({...promoForm, description: e.target.value})} />
              </div>
              <Input label="Original Price" type="number" step="0.01" value={promoForm.original_price} onChange={(e) => setPromoForm({...promoForm, original_price: parseFloat(e.target.value) || 0})} />
              <Input label="Promo Price" type="number" step="0.01" value={promoForm.promo_price} onChange={(e) => setPromoForm({...promoForm, promo_price: parseFloat(e.target.value) || 0})} />
              <Input label="Start Date" type="date" value={promoForm.start_date} onChange={(e) => setPromoForm({...promoForm, start_date: e.target.value})} />
              <Input label="End Date" type="date" value={promoForm.end_date} onChange={(e) => setPromoForm({...promoForm, end_date: e.target.value})} />
              <Input label="Product IDs (comma separated)" value={String(promoForm.product_ids || []).join(', ')} onChange={handlePromoProductIdsChange} />
              <Input label="Category IDs (comma separated)" value={String(promoForm.category_ids || []).join(', ')} onChange={handlePromoCategoryIdsChange} />
              <Input label="Display Order" type="number" value={promoForm.display_order} onChange={(e) => setPromoForm({...promoForm, display_order: parseInt(e.target.value) || 0})} />
              <Input label="CTA Label" value={promoForm.cta_label} onChange={(e) => setPromoForm({...promoForm, cta_label: e.target.value})} />
              <Input label="CTA URL" value={promoForm.cta_url} onChange={(e) => setPromoForm({...promoForm, cta_url: e.target.value})} />
              <div className="form-group md:col-span-2 flex flex-wrap gap-4">
                <label className="flex items-center gap-2"><input type="checkbox" checked={promoForm.is_active} onChange={(e) => setPromoForm({...promoForm, is_active: e.target.checked})} /> Active</label>
                <label className="flex items-center gap-2"><input type="checkbox" checked={promoForm.is_featured} onChange={(e) => setPromoForm({...promoForm, is_featured: e.target.checked})} /> Featured</label>
              </div>
              <div className="form-group md:col-span-2 flex justify-end gap-3 pt-4 border-t">
                <Button variant="secondary" type="button" onClick={() => { setShowPromoForm(false); setEditingPromo(null); setPromoForm(initialPromoForm()); }}>Cancel</Button>
                <Button type="submit">{editingPromo ? 'Update' : 'Create'}</Button>
              </div>
            </form>
          </Modal>

          {/* Hero Form Modal */}
          <Modal isOpen={showHeroForm} onClose={() => { setShowHeroForm(false); setEditingHero(null); setHeroForm(initialHeroForm()); }} title={editingHero ? 'Edit Hero Slide' : 'Add Hero Slide'} size="md">
            <form onSubmit={handleHeroSubmit} className="grid grid-cols-1 gap-4 p-2 max-h-[85vh] overflow-y-auto">
              <Input label="Title" value={heroForm.title} onChange={(e) => setHeroForm({...heroForm, title: e.target.value})} required />
              <Input label="Subtitle" value={heroForm.subtitle} onChange={(e) => setHeroForm({...heroForm, subtitle: e.target.value})} />
              <div className="form-group">
                <label className="form-label">Description</label>
                <Textarea rows={3} value={heroForm.description} onChange={(e) => setHeroForm({...heroForm, description: e.target.value})} />
              </div>
              <Input label="CTA Label" value={heroForm.cta_label} onChange={(e) => setHeroForm({...heroForm, cta_label: e.target.value})} />
              <Input label="CTA URL" value={heroForm.cta_url} onChange={(e) => setHeroForm({...heroForm, cta_url: e.target.value})} />
              <div className="form-group">
                <label className="form-label">Image URL</label>
                <div className="flex gap-2">
                  <Input value={heroForm.image_url} onChange={(e) => setHeroForm({...heroForm, image_url: e.target.value})} className="flex-1" />
                  <label className="btn btn-secondary">
                    <Upload size={18} />
                    <input type="file" accept="image/*" onChange={(e) => e.target.files?.[0] && handleImageUpload(url => setHeroForm({...heroForm, image_url: url}), e.target.files[0])} className="sr-only" />
                  </label>
                </div>
                {heroForm.image_url && <img src={heroForm.image_url} alt="Preview" className="mt-2 h-32 object-cover rounded-lg" />}
              </div>
              <Input label="Sort Order" type="number" value={heroForm.sort_order} onChange={(e) => setHeroForm({...heroForm, sort_order: parseInt(e.target.value) || 0})} />
              <div className="form-group flex items-center gap-2">
                <input type="checkbox" id="hero-published" checked={heroForm.is_published} onChange={(e) => setHeroForm({...heroForm, is_published: e.target.checked})} />
                <label htmlFor="hero-published" className="cursor-pointer">Published</label>
              </div>
              <div className="form-group flex justify-end gap-3 pt-4 border-t">
                <Button variant="secondary" type="button" onClick={() => { setShowHeroForm(false); setEditingHero(null); setHeroForm(initialHeroForm()); }}>Cancel</Button>
                <Button type="submit">{editingHero ? 'Update' : 'Create'}</Button>
              </div>
            </form>
          </Modal>

          {/* Deal Form Modal */}
          <Modal isOpen={showDealForm} onClose={() => { setShowDealForm(false); setEditingDeal(null); setDealForm(initialDealForm()); }} title={editingDeal ? 'Edit Deal' : 'Add Deal'} size="lg">
            <form onSubmit={handleDealSubmit} className="grid grid-cols-1 md:grid-cols-2 gap-4 p-2 max-h-[85vh] overflow-y-auto">
              <Input label="Title" value={dealForm.title} onChange={(e) => setDealForm({...dealForm, title: e.target.value})} required />
              <div className="form-group">
                <label className="form-label">Description</label>
                <Textarea rows={3} value={dealForm.description} onChange={(e) => setDealForm({...dealForm, description: e.target.value})} />
              </div>
              <Input label="Deal Type" value={dealForm.deal_type} onChange={(e) => setDealForm({...dealForm, deal_type: e.target.value})} />
              <Input label="Original Price" type="number" step="0.01" value={dealForm.original_price} onChange={(e) => setDealForm({...dealForm, original_price: parseFloat(e.target.value) || 0})} />
              <Input label="Deal Price" type="number" step="0.01" value={dealForm.deal_price} onChange={(e) => setDealForm({...dealForm, deal_price: parseFloat(e.target.value) || 0})} />
              <Input label="Discount Info" value={dealForm.discount_info} onChange={(e) => setDealForm({...dealForm, discount_info: e.target.value})} />
              <Input label="Product IDs (comma separated)" value={String(dealForm.product_ids || []).join(', ')} onChange={handleDealProductIdsChange} />
              <Input label="Start Date" type="date" value={dealForm.start_date} onChange={(e) => setDealForm({...dealForm, start_date: e.target.value})} />
              <Input label="End Date" type="date" value={dealForm.end_date} onChange={(e) => setDealForm({...dealForm, end_date: e.target.value})} />
              <Input label="Display Order" type="number" value={dealForm.display_order} onChange={(e) => setDealForm({...dealForm, display_order: parseInt(e.target.value) || 0})} />
              <div className="form-group">
                <label className="form-label">Image URL</label>
                <div className="flex gap-2">
                  <Input value={dealForm.image_url} onChange={(e) => setDealForm({...dealForm, image_url: e.target.value})} className="flex-1" />
                  <label className="btn btn-secondary">
                    <Upload size={18} />
                    <input type="file" accept="image/*" onChange={(e) => e.target.files?.[0] && handleImageUpload(url => setDealForm({...dealForm, image_url: url}), e.target.files[0])} className="sr-only" />
                  </label>
                </div>
                {dealForm.image_url && <img src={dealForm.image_url} alt="Preview" className="mt-2 h-32 object-cover rounded-lg" />}
              </div>
              <div className="form-group flex items-center gap-2">
                <input type="checkbox" id="deal-active" checked={dealForm.is_active} onChange={(e) => setDealForm({...dealForm, is_active: e.target.checked})} />
                <label htmlFor="deal-active" className="cursor-pointer">Active</label>
              </div>
              <div className="form-group flex items-center gap-2">
                <input type="checkbox" id="deal-featured" checked={dealForm.is_featured} onChange={(e) => setDealForm({...dealForm, is_featured: e.target.checked})} />
                <label htmlFor="deal-featured" className="cursor-pointer">Featured</label>
              </div>
              <div className="form-group md:col-span-2 flex justify-end gap-3 pt-4 border-t">
                <Button variant="secondary" type="button" onClick={() => { setShowDealForm(false); setEditingDeal(null); setDealForm(initialDealForm()); }}>Cancel</Button>
                <Button type="submit">{editingDeal ? 'Update' : 'Create'}</Button>
              </div>
            </form>
          </Modal>

          {/* Loyalty Adjust Modal */}
          <Modal isOpen={showLoyaltyAdjust} onClose={() => { setShowLoyaltyAdjust(false); setLoyaltyAdjust({ accountId: 0, points: 0, reason: '', type: 'adjustment' }); }} title="Adjust Loyalty Points" size="md">
            <form onSubmit={handleLoyaltyAdjust} className="grid grid-cols-1 gap-4 p-2">
              {loyaltyAdjust.accountId === 0 && (
                <Select label="Customer" options={loyaltyCustomers.map(c => ({ value: String(c.id), label: `${c.customer_name || '—'} (${c.phone})` }))} value={String(loyaltyAdjust.accountId)} onChange={(e) => setLoyaltyAdjust({...loyaltyAdjust, accountId: parseInt(e.target.value)})} placeholder="Select customer" />
              )}
              <Input label="Points" type="number" value={loyaltyAdjust.points} onChange={(e) => setLoyaltyAdjust({...loyaltyAdjust, points: parseInt(e.target.value) || 0})} required />
              <Input label="Reason" value={loyaltyAdjust.reason} onChange={(e) => setLoyaltyAdjust({...loyaltyAdjust, reason: e.target.value})} required />
              <Select label="Type" options={[
                { value: 'adjustment', label: 'Adjustment' },
                { value: 'bonus', label: 'Bonus' },
                { value: 'penalty', label: 'Penalty' },
              ]} value={loyaltyAdjust.type} onChange={(e) => setLoyaltyAdjust({...loyaltyAdjust, type: e.target.value})} />
              <div className="flex justify-end gap-3 pt-4 border-t">
                <Button variant="secondary" type="button" onClick={() => { setShowLoyaltyAdjust(false); setLoyaltyAdjust({ accountId: 0, points: 0, reason: '', type: 'adjustment' }); }}>Cancel</Button>
                <Button type="submit">Apply Adjustment</Button>
              </div>
            </form>
          </Modal>
        </main>
      </div>
    </div>
  )
}

// ============================================================
// ADMIN COMPONENT HELPERS
// ============================================================

function StatCard({ label, value, variant = 'default' }: { label: string; value: string; variant?: 'default' | 'success' | 'warning' | 'error' }) {
  const variantStyles = {
    default: 'border-l-4 border-primary',
    success: 'border-l-4 border-success',
    warning: 'border-l-4 border-warning',
    error: 'border-l-4 border-error',
  }

  return (
    <Card className={`${variantStyles[variant]} p-6`}>
      <p className="text-tertiary text-sm font-medium mb-1">{label}</p>
      <p className="text-3xl font-semibold text-primary">{value}</p>
    </Card>
  )
}

function ProductTable({ products, onEdit, onDelete, loading }: { products: Product[]; onEdit: (p: Product) => void; onDelete: (id: number) => void; loading: boolean }) {
  const columns = [
    { key: 'image', header: 'Image', width: '60px', render: (p: Product) => (
      <img src={p.image_url || '/images/products/fresh-fish.jpg'} alt="" width="50" height="50" className="rounded-lg object-cover" />
    )},
    { key: 'name', header: 'Name', render: (p: Product) => (
      <span className="font-medium">{p.name}</span>
    )},
    { key: 'category', header: 'Category', width: '140px' },
    { key: 'selling_price', header: 'Price', width: '120px', render: (p: Product) => formatKsh(p.selling_price) },
    { key: 'stock_quantity', header: 'Stock', width: '100px', render: (p: Product) => (
      <span className={p.stock_quantity <= p.minimum_stock && p.is_available ? 'text-warning font-medium' : ''}>
        {p.stock_quantity} {p.stock_quantity <= p.minimum_stock && p.is_available && <Badge variant="warning" className="ml-1">Low</Badge>}
      </span>
    )},
    { key: 'status', header: 'Status', width: '120px', render: (p: Product) => (
      <Badge variant={p.is_available ? 'success' : 'neutral'}>{p.status}</Badge>
    )},
    { key: 'actions', header: 'Actions', width: '100px', render: (p: Product) => (
      <div className="flex gap-2">
        <Button variant="ghost" size="sm" onClick={(e) => { e.stopPropagation(); onEdit(p); }}><Edit size={16} /></Button>
        <Button variant="error" size="sm" onClick={(e) => { e.stopPropagation(); onDelete(p.id); }}><Trash2 size={16} /></Button>
      </div>
    )},
  ]

  return <Table columns={columns} data={products} keyField="id" loading={loading} emptyMessage="No products found" striped hoverable />
}

function PromotionsTable({ promotions, onEdit, onDelete, loading }: { promotions: any[]; onEdit: (p: any) => void; onDelete: (id: number) => void; loading: boolean }) {
  const columns = [
    { key: 'image', header: 'Image', width: '60px', render: (p: any) => (
      <img src={p.image_url || '/images/products/fresh-fish.jpg'} alt="" width="50" height="50" className="rounded-lg object-cover" />
    )},
    { key: 'title', header: 'Title', render: (p: any) => <span className="font-medium">{p.title}</span> },
    { key: 'discount_type', header: 'Type', width: '120px', render: (p: any) => <Badge variant="primary">{p.discount_type}</Badge> },
    { key: 'discount_value', header: 'Discount', width: '120px', render: (p: any) => p.discount_type === 'percentage' ? `${p.discount_value}%` : formatKsh(p.discount_value) },
    { key: 'validity', header: 'Validity', width: '200px', render: (p: any) => (
      <span className="text-sm">
        {p.start_date ? new Date(p.start_date).toLocaleDateString() : 'Anytime'} – 
        {p.end_date ? new Date(p.end_date).toLocaleDateString() : 'No expiry'}
      </span>
    )},
    { key: 'status', header: 'Status', width: '120px', render: (p: any) => (
      <Badge variant={p.is_active && p.is_currently_active ? 'success' : 'neutral'}>
        {p.is_active ? 'Active' : 'Inactive'}
      </Badge>
    )},
    { key: 'actions', header: 'Actions', width: '100px', render: (p: any) => (
      <div className="flex gap-2">
        <Button variant="ghost" size="sm" onClick={(e) => { e.stopPropagation(); onEdit(p); }}><Edit size={16} /></Button>
        <Button variant="error" size="sm" onClick={(e) => { e.stopPropagation(); onDelete(p.id); }}><Trash2 size={16} /></Button>
      </div>
    )},
  ]

  return <Table columns={columns} data={promotions} keyField="id" loading={loading} emptyMessage="No promotions found" striped hoverable />
}

function HeroGrid({ slides, onEdit, onDelete, loading }: { slides: any[]; onEdit: (s: any) => void; onDelete: (id: number) => void; loading: boolean }) {
  if (loading) return <LoadingState message="Loading slides…" />
  if (slides.length === 0) return <EmptyState title="No hero slides" message="Create your first hero slide to get started" action={{ label: 'Add Slide', onClick: () => {} }} />

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
      {slides.map((slide) => (
        <Card key={slide.id} className="p-4" hover>
          <img src={slide.image_url} alt="" className="w-full h-40 object-cover rounded-lg mb-3" />
          <h4 className="font-medium mb-1">{slide.title}</h4>
          <p className="text-tertiary text-sm mb-3">{slide.subtitle}</p>
          <div className="flex gap-2">
            <Button variant="ghost" size="sm" className="flex-1" onClick={() => onEdit(slide)}><Edit size={16} /> Edit</Button>
            <Button variant="error" size="sm" onClick={() => onDelete(slide.id)}><Trash2 size={16} /></Button>
          </div>
        </Card>
      ))}
    </div>
  )
}

function CategoriesGrid({ categories, onEdit, onDelete, loading }: { categories: any[]; onEdit: (c: any) => void; onDelete: (id: number) => void; loading: boolean }) {
  if (loading) return <LoadingState message="Loading categories…" />
  if (categories.length === 0) return <EmptyState title="No categories" message="Create your first category to get started" action={{ label: 'Add Category', onClick: () => {} }} />

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
      {categories.map((category) => (
        <Card key={category.id} className="p-4" hover>
          <img src={category.image_url || '/images/products/fresh-fish.jpg'} alt="" className="w-full h-40 object-cover rounded-lg mb-3" />
          <h4 className="font-medium mb-1">{category.name}</h4>
          <p className="text-tertiary text-sm mb-3">Order: {category.display_order} · {category.is_active ? 'Active' : 'Inactive'} · {category.show_on_homepage ? 'Homepage' : 'Hidden'}</p>
          <div className="flex gap-2">
            <Button variant="ghost" size="sm" className="flex-1" onClick={() => onEdit(category)}><Edit size={16} /> Edit</Button>
            <Button variant="error" size="sm" onClick={() => onDelete(category.id)}><Trash2 size={16} /></Button>
          </div>
        </Card>
      ))}
    </div>
  )
}

function DealsTable({ deals, onEdit, onDelete, loading }: { deals: any[]; onEdit: (d: any) => void; onDelete: (id: number) => void; loading: boolean }) {
  const columns = [
    { key: 'image', header: 'Image', width: '60px', render: (d: any) => (
      <img src={d.image_url || '/images/products/fresh-fish.jpg'} alt="" width="50" height="50" className="rounded-lg object-cover" />
    )},
    { key: 'title', header: 'Title', render: (d: any) => <span className="font-medium">{d.title}</span> },
    { key: 'deal_type', header: 'Type', width: '120px', render: (d: any) => <Badge variant="primary">{d.deal_type}</Badge> },
    { key: 'original_price', header: 'Original', width: '120px', render: (d: any) => formatKsh(d.original_price) },
    { key: 'deal_price', header: 'Deal Price', width: '120px', render: (d: any) => <span className="font-bold text-accent">{formatKsh(d.deal_price)}</span> },
    { key: 'discount', header: 'Discount', width: '120px', render: (d: any) => d.discount_info || `${Math.round((1 - d.deal_price / d.original_price) * 100)}%` },
    { key: 'status', header: 'Status', width: '120px', render: (d: any) => {
      const active = d.is_active;
      return <Badge variant={active ? 'success' : 'neutral'}>{active ? 'Active' : 'Inactive'}</Badge>
    } },
    { key: 'actions', header: 'Actions', width: '100px', render: (d: any) => (
      <div className="flex gap-2">
        <Button variant="ghost" size="sm" onClick={(e) => { e.stopPropagation(); onEdit(d); }}><Edit size={16} /></Button>
        <Button variant="error" size="sm" onClick={(e) => { e.stopPropagation(); onDelete(d.id); }}><Trash2 size={16} /></Button>
      </div>
    )},
  ]

  return <Table columns={columns} data={deals} keyField="id" loading={loading} emptyMessage="No deals found" striped hoverable />
}

function OrdersTable({ orders, onStatusChange, loading }: { orders: Order[]; onStatusChange: (id: number, status: string) => void; loading: boolean }) {
  const columns = [
    { key: 'order_number', header: 'Order #', width: '140px', render: (o: Order) => <span className="font-mono text-sm">{o.order_number}</span> },
    { key: 'tracking_number', header: 'Tracking', width: '160px', render: (o: Order) => <span className="font-mono text-sm">{o.tracking_number}</span> },
    { key: 'customer', header: 'Customer', width: '200px', render: (o: Order) => (
      <div>
        <span className="font-medium">{o.customer_name}</span>
        <br /><span className="text-tertiary text-sm">{o.customer_phone}</span>
      </div>
    )},
    { key: 'items', header: 'Items', width: '80px', render: (o: Order) => `${o.items.length} item${o.items.length > 1 ? 's' : ''}` },
    { key: 'total', header: 'Total', width: '120px', render: (o: Order) => <span className="font-semibold">{formatKsh(o.total)}</span> },
    { key: 'status', header: 'Status', width: '160px', render: (o: Order) => (
      <select className="form-select form-select-sm" value={o.order_status} onChange={(e) => { e.stopPropagation(); onStatusChange(o.id, e.target.value); }}>
        <option value="PENDING_CONFIRMATION">Pending</option>
        <option value="PROCESSING">Processing</option>
        <option value="OUT_FOR_DELIVERY">Out for Delivery</option>
        <option value="DELIVERED">Delivered</option>
        <option value="CANCELLED">Cancelled</option>
      </select>
    )},
    { key: 'payment', header: 'Payment', width: '120px', render: (o: Order) => {
      const paid = o.payment_status === 'PAID';
      return <Badge variant={paid ? 'success' : 'warning'}>{o.payment_status}</Badge>
    } },
    { key: 'date', header: 'Date', width: '120px', render: (o: Order) => <span className="text-sm">{new Date(o.created_at).toLocaleDateString()}</span> },
    { key: 'actions', header: 'Actions', width: '80px', render: (o: Order) => (
      <Button variant="ghost" size="sm" onClick={(e) => { e.stopPropagation(); navigate(`/tracking/${o.tracking_number}`); }}><Eye size={16} /></Button>
    )},
  ]

  return <Table columns={columns} data={orders} keyField="id" loading={loading} emptyMessage="No orders found" striped hoverable />
}

function LoyaltyTable({ customers, onAdjust, loading }: { customers: LoyaltyAccount[]; onAdjust: (c: LoyaltyAccount) => void; loading: boolean }) {
  const columns = [
    { key: 'name', header: 'Customer', render: (c: LoyaltyAccount) => <span className="font-medium">{c.customer_name || '—'}</span> },
    { key: 'phone', header: 'Phone', width: '160px' },
    { key: 'available_points', header: 'Available Points', width: '160px', render: (c: LoyaltyAccount) => <span className="font-bold text-accent">{c.available_points.toLocaleString()}</span> },
    { key: 'total_earned', header: 'Total Earned', width: '140px', render: (c: LoyaltyAccount) => c.total_earned.toLocaleString() },
    { key: 'total_redeemed', header: 'Total Redeemed', width: '140px', render: (c: LoyaltyAccount) => c.total_redeemed.toLocaleString() },
    { key: 'status', header: 'Status', width: '120px', render: (c: LoyaltyAccount) => {
      const active = c.is_active;
      return <Badge variant={active ? 'success' : 'neutral'}>{active ? 'Active' : 'Inactive'}</Badge>
    } },
    { key: 'actions', header: 'Actions', width: '120px', render: (c: LoyaltyAccount) => (
      <Button variant="ghost" size="sm" onClick={() => onAdjust(c)}><Gift size={16} /> Adjust</Button>
    )},
  ]

  return <Table columns={columns} data={customers} keyField="id" loading={loading} emptyMessage="No loyalty customers found" striped hoverable />
}

function WalletRechargesTable({ recharges, onApprove, onReject, loading }: { recharges: RechargeRequest[]; onApprove: (r: RechargeRequest) => void; onReject: (r: RechargeRequest) => void; loading: boolean }) {
  const columns = [
    { key: 'id', header: 'ID', width: '80px', render: (r: RechargeRequest) => <span className="font-mono text-sm">#{r.id}</span> },
    { key: 'customer_name', header: 'Customer', width: '180px', render: (r: RechargeRequest) => (
      <div>
        <span className="font-medium">{r.customer_name || '—'}</span>
        <br /><span className="text-tertiary text-sm phone-number">{r.phone || '—'}</span>
      </div>
    )},
    { key: 'amount', header: 'Amount', width: '120px', render: (r: RechargeRequest) => <span className="font-semibold text-accent">{formatKsh(r.amount)}</span> },
    { key: 'payment_reference', header: 'Reference', width: '180px', render: (r: RechargeRequest) => <span className="font-mono text-sm">{r.payment_reference}</span> },
    { key: 'payment_method', header: 'Method', width: '120px', render: (r: RechargeRequest) => r.payment_method },
    { key: 'status', header: 'Status', width: '140px', render: (r: RechargeRequest) => (
      <Badge variant={
        r.status === 'approved' ? 'success' :
        r.status === 'rejected' ? 'error' :
        'warning'
      }>{r.status.charAt(0).toUpperCase() + r.status.slice(1)}</Badge>
    )},
    { key: 'created_at', header: 'Requested', width: '140px', render: (r: RechargeRequest) => <span className="text-sm">{new Date(r.created_at).toLocaleDateString()}</span> },
    { key: 'actions', header: 'Actions', width: '160px', render: (r: RechargeRequest) => (
      <div className="flex gap-1">
        {r.status === 'pending' && (
          <>
            <Button variant="success" size="sm" onClick={() => onApprove(r)}><CheckCircle size={16} /> Approve</Button>
            <Button variant="error" size="sm" onClick={() => onReject(r)}><XCircle size={16} /> Reject</Button>
          </>
        )}
        {r.status !== 'pending' && (
          <span className="text-tertiary text-sm">Processed</span>
        )}
      </div>
    )},
  ]

  return <Table columns={columns} data={recharges} keyField="id" loading={loading} emptyMessage="No recharge requests found" striped hoverable />
}