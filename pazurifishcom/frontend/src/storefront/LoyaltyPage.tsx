import React, { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { getLegalSessionId } from '../lib/legal-session'
import {
  Gift,
  ArrowLeft,
  Eye,
  Plus,
  Minus,
  LogOut,
  Menu,
  X,
  Shield,
  TrendingUp,
  Users,
  CreditCard,
  History,
  RefreshCw,
  Bell,
  EyeOff,
  AlertCircle,
  CheckCircle,
  Wallet,
  MinusCircle,
  ShoppingBag,
  UserRound,
  ChevronRight,
  ChevronLeft,
  Clock,
  Loader2,
  ChevronDown,
  ChevronUp,
  Download,
  Upload,
  Filter,
  Search,
  MoreHorizontal,
} from 'lucide-react'
import { apiUrl, clearApiCache, customerApi, loyaltyApi, walletApi, formatKsh, type LoyaltyAccount, type LoyaltySettings, type LoyaltyTransaction, type WalletAccount, type WalletTransaction, type Order } from './shared'
import { formatKenyanPhone, toKenyanNationalInput } from '../lib/phone'
import { Button, Input, Badge, Modal, LoadingState, EmptyState, PageHeader, Card, Section, Table } from '../components/SharedComponents'
import PazuriBrand from '../components/PazuriBrand/PazuriBrand.jsx'
import './LoyaltyPage.css'

interface LoyaltyMetricCardProps {
  icon: React.ReactNode
  label: string
  value: string
  detail: string
  tone: 'blue' | 'orange'
}

function LoyaltyMetricCard({ icon, label, value, detail, tone }: LoyaltyMetricCardProps) {
  return (
    <article className={`loyalty-metric-card loyalty-metric-card--${tone}`}>
      <span className="loyalty-metric-card__icon" aria-hidden="true">{icon}</span>
      <div className="loyalty-metric-card__content">
        <p className="loyalty-metric-card__label">{label}</p>
        <strong className="loyalty-metric-card__value numeric-text">{value}</strong>
        <span className="loyalty-metric-card__detail">{detail}</span>
      </div>
    </article>
  )
}

export default function LoyaltyPage() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const isAccountPage = pathname === '/account' || pathname === '/login' || pathname === '/register' || pathname === '/wallet' || pathname === '/orders' || pathname === '/transactions'
  const isRewardsPage = pathname === '/loyalty' || pathname === '/rewards'
  const isCustomerAuthRoute = pathname === '/login' || pathname === '/register'
  const isRecoveryRoute = pathname === '/forgot-password' || pathname === '/reset-password'
  const [loyaltyToken, setLoyaltyToken] = useState<string | null>(() => localStorage.getItem('pazuri-loyalty-token'))
  const [customer, setCustomer] = useState<any>(null)
  const [loyaltyAccount, setLoyaltyAccount] = useState<LoyaltyAccount | null>(null)
  const [loyaltySettings, setLoyaltySettings] = useState<LoyaltySettings | null>(null)
  const [loyaltyTransactions, setLoyaltyTransactions] = useState<LoyaltyTransaction[]>([])
  const [walletAccount, setWalletAccount] = useState<WalletAccount | null>(null)
  const [walletTransactions, setWalletTransactions] = useState<WalletTransaction[]>([])
  const [customerOrders, setCustomerOrders] = useState<Order[]>([])
  const [ordersLoading, setOrdersLoading] = useState(false)
  const [ordersError, setOrdersError] = useState('')
  const [walletError, setWalletError] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [showPinModal, setShowPinModal] = useState(() => (
    (pathname === '/login' || pathname === '/register') && !localStorage.getItem('pazuri-loyalty-token')
  ))
  const [pinMode, setPinMode] = useState<'register' | 'login'>(() => pathname === '/register' ? 'register' : 'login')
  const [pinForm, setPinForm] = useState({
    fullName: '',
    email: '',
    phone: '',
    pin: '',
    confirmPin: '',
  })
  const [showPin, setShowPin] = useState(false)
  const [privacyAccepted, setPrivacyAccepted] = useState(false)
  const [balanceVisible, setBalanceVisible] = useState(true)
  const [loyaltyPage, setLoyaltyPage] = useState(1)
  const [loyaltyLoading, setLoyaltyLoading] = useState(false)
  const [walletPage, setWalletPage] = useState(1)
  const [walletLoading, setWalletLoading] = useState(false)

  const handlePinInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target
    const digitsOnly = value.replace(/\D/g, '')
    const nextValue = name === 'phone'
      ? toKenyanNationalInput(value)
      : name === 'email'
        ? value.slice(0, 200)
        : digitsOnly.slice(0, 4)
    setPinForm(prev => ({ ...prev, [name]: nextValue }))
  }

  const loadAccount = async () => {
    if (!loyaltyToken) return
    try {
      const { customer: customerData, loyalty } = await customerApi.me(loyaltyToken)
      setCustomer(customerData)
      setLoyaltyAccount(loyalty)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load account')
      if (err instanceof Error && err.message.includes('Unauthorized')) {
        handleLogout()
      }
    }
  }

  const loadSettings = async () => {
    try {
      const { settings } = await loyaltyApi.settings.get()
      setLoyaltySettings(settings)
    } catch (err) {
      console.error('Failed to load loyalty settings:', err)
    }
  }

  const loadCustomerOrders = async () => {
    if (!loyaltyToken) {
      setCustomerOrders([])
      setOrdersError('')
      setOrdersLoading(false)
      return
    }
    setOrdersLoading(true)
    try {
      const { orders } = await customerApi.orders(loyaltyToken)
      setCustomerOrders(orders)
      setOrdersError('')
    } catch (ordersLoadError) {
      setCustomerOrders([])
      setOrdersError(ordersLoadError instanceof Error ? ordersLoadError.message : 'Unable to load your order history.')
    } finally {
      setOrdersLoading(false)
    }
  }

  const loadLoyaltyTransactions = async () => {
    if (!loyaltyToken || !loyaltyAccount) return
    setLoyaltyLoading(true)
    try {
      const res = await loyaltyApi.transactions(loyaltyToken, loyaltyPage, 20)
      setLoyaltyTransactions(res.transactions)
    } catch (err) {
      console.error('Failed to load loyalty transactions:', err)
    } finally {
      setLoyaltyLoading(false)
    }
  }

  const loadWalletData = async () => {
    if (!loyaltyToken) return
    setWalletLoading(true)
    setWalletError('')
    try {
      const [walletRes, txRes] = await Promise.allSettled([
        walletApi.getBalance(loyaltyToken),
        walletApi.getTransactions(loyaltyToken, walletPage, 20),
      ])
      const failures: string[] = []
      if (walletRes.status === 'fulfilled') setWalletAccount(walletRes.value.wallet)
      else failures.push(walletRes.reason instanceof Error ? walletRes.reason.message : 'Unable to load wallet balance.')
      if (txRes.status === 'fulfilled') setWalletTransactions(txRes.value.transactions)
      else failures.push(txRes.reason instanceof Error ? txRes.reason.message : 'Unable to load wallet transactions.')
      setWalletError(failures.join(' '))
    } catch (err) {
      setWalletError(err instanceof Error ? err.message : 'Unable to load wallet data.')
    } finally {
      setWalletLoading(false)
    }
  }

  useEffect(() => {
    loadAccount()
    loadSettings()
    if (isAccountPage) {
      loadCustomerOrders()
    } else {
      setCustomerOrders([])
    }
  }, [loyaltyToken, isAccountPage])

  useEffect(() => {
    if (loyaltyToken && loyaltyAccount && isRewardsPage) {
      loadLoyaltyTransactions()
    }
  }, [loyaltyToken, loyaltyAccount, loyaltyPage, isRewardsPage])

  useEffect(() => {
    if (loyaltyToken && isAccountPage) {
      loadWalletData()
    } else {
      setWalletAccount(null)
      setWalletTransactions([])
    }
  }, [loyaltyToken, walletPage, isAccountPage])

  useEffect(() => {
    if (isCustomerAuthRoute && !loyaltyToken) {
      setPinMode(pathname === '/register' ? 'register' : 'login')
      setShowPinModal(true)
    } else {
      setShowPinModal(false)
    }
  }, [isCustomerAuthRoute, loyaltyToken, pathname])

  useEffect(() => {
    if (!loyaltyToken || (pathname !== '/orders' && pathname !== '/transactions')) return
    const targetId = pathname === '/orders' ? 'customer-orders' : 'wallet-transactions'
    const scrollTimer = window.setTimeout(() => {
      const target = document.getElementById(targetId)
      if (target && typeof target.scrollIntoView === 'function') {
        target.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }
    }, 0)
    return () => window.clearTimeout(scrollTimer)
  }, [loyaltyToken, pathname])

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const { token, customer: customerData, loyalty } = await customerApi.login(pinForm.phone, pinForm.pin)
      clearApiCache()
      localStorage.setItem('pazuri-loyalty-token', token)
      setLoyaltyToken(token)
      setCustomer(customerData)
      setLoyaltyAccount(loyalty)
      setShowPinModal(false)
      setPinForm({ fullName: '', email: '', phone: '', pin: '', confirmPin: '' })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      if (!privacyAccepted) {
        throw new Error('Accept the Privacy Policy before creating an account.')
      }
      const termsResponse = await fetch(apiUrl('legal/session/accept'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: getLegalSessionId(),
          terms_version: '1.0',
          accepted: true,
        }),
      })
      if (!termsResponse.ok) {
        const termsPayload = await termsResponse.json().catch(() => ({}))
        throw new Error(termsPayload.error || 'Accept the Terms and Conditions before creating an account.')
      }
      const { token, customer: customerData, loyalty } = await customerApi.register(
        pinForm.fullName,
        pinForm.phone,
        pinForm.pin,
        pinForm.confirmPin,
        getLegalSessionId(),
        privacyAccepted,
        pinForm.email,
      )
      clearApiCache()
      localStorage.setItem('pazuri-loyalty-token', token)
      setLoyaltyToken(token)
      setCustomer(customerData)
      setLoyaltyAccount(loyalty)
      setShowPinModal(false)
      setPinForm({ fullName: '', email: '', phone: '', pin: '', confirmPin: '' })
      setPrivacyAccepted(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed')
    } finally {
      setLoading(false)
    }
  }

  const handleLogout = () => {
    if (loyaltyToken) {
      customerApi.logout(loyaltyToken).catch((logoutError) => {
        console.error('Customer session revocation failed during local logout.', logoutError)
      })
    }
    clearApiCache()
    localStorage.removeItem('pazuri-loyalty-token')
    setLoyaltyToken(null)
    setCustomer(null)
    setLoyaltyAccount(null)
    setWalletAccount(null)
    setWalletTransactions([])
    setCustomerOrders([])
    setOrdersError('')
    setWalletError('')
  }

  const pointValueKes = Number(loyaltySettings?.point_value_kes || 0)
  const pointsPerKes = Number(loyaltySettings?.points_per_kes || 0)
  const minimumRedemption = Number(loyaltySettings?.min_redemption_points || 0)
  const monetaryValue = loyaltyAccount ? loyaltyAccount.available_points * pointValueKes : 0
  const earningsRule = pointsPerKes > 0
    ? pointsPerKes < 1
      ? `Earn 1 point for every ${formatKsh(1 / pointsPerKes)} spent on eligible orders.`
      : `Earn ${pointsPerKes} point${pointsPerKes === 1 ? '' : 's'} for every KSh 1 spent on eligible orders.`
    : 'Points are awarded according to the current rewards programme rules.'

  return (
    <div className={`loyalty-page${isCustomerAuthRoute || isRecoveryRoute ? ' loyalty-page--auth' : ''}`} id="account">
      <header className="detail-topbar loyalty-site-header">
        <div className="loyalty-site-header__inner">
          <Link to="/" className="detail-topbar-home" aria-label="Pazuri Fish home">
            <PazuriBrand iconSize={40} />
          </Link>
          <div className="detail-topbar-actions loyalty-site-header__actions">
            {loyaltyToken ? (
              <>
                <Button variant="ghost" size="sm" aria-label="View rewards points" onClick={() => navigate('/loyalty')}>
                  <History size={20} />
                </Button>
                <Button variant="ghost" size="sm" aria-label="Log out" onClick={handleLogout}>
                  <LogOut size={20} />
                </Button>
              </>
            ) : (
              <Button variant="primary" size="sm" onClick={() => navigate('/login')}>
                <UserRound size={18} /> Sign in
              </Button>
            )}
          </div>
        </div>
      </header>

      <main className="loyalty-main">
        {!loyaltyToken ? (
          isRecoveryRoute ? (
            <section className="loyalty-recovery-card" aria-labelledby="loyalty-recovery-title">
              <div className="loyalty-auth-brand"><PazuriBrand iconSize={52} /></div>
              <span className="loyalty-eyebrow">CUSTOMER ACCOUNT SUPPORT</span>
              <h1 id="loyalty-recovery-title">
                {pathname === '/forgot-password' ? 'Need help signing in?' : 'Reset your customer PIN'}
              </h1>
              <p>
                Pazuri Fish customer accounts use your mobile number and a four-digit PIN, not a password. For security,
                PIN resets are handled after our team verifies your identity; there is no self-service password reset.
              </p>
              <div className="loyalty-recovery-note">
                <Shield size={20} aria-hidden="true" />
                <span>Visit the shop and ask staff to verify your account and issue a one-time PIN setup code. Never share your PIN or setup code with anyone.</span>
              </div>
              <div className="loyalty-recovery-actions">
                <Button variant="primary" size="lg" onClick={() => navigate('/login')}>Back to sign in</Button>
                <Link to={pathname === '/forgot-password' ? '/reset-password' : '/forgot-password'}>
                  {pathname === '/forgot-password' ? 'PIN reset information' : 'Forgot your PIN?'}
                </Link>
                <Link to="/account">Return to account</Link>
              </div>
            </section>
          ) : isCustomerAuthRoute ? (
            <section className="loyalty-auth-intro" aria-label="Pazuri Fish customer account">
              <div className="loyalty-auth-brand"><PazuriBrand iconSize={60} light /></div>
              <span className="loyalty-eyebrow">PAZURI FISH CUSTOMER ACCOUNT</span>
              <h1>{pinMode === 'register' ? 'A better way to enjoy every order.' : 'Welcome back to Pazuri Fish.'}</h1>
              <p>Sign in securely with your registered mobile number and four-digit PIN to see your wallet, rewards, and orders.</p>
              <div className="loyalty-auth-assurance"><Shield size={20} /> Your account stays protected by your four-digit PIN.</div>
            </section>
          ) : (
          <div className="loyalty-landing">
            <div className="loyalty-hero">
              <div className="loyalty-hero-icon">
                <Gift size={48} />
              </div>
              <p className="loyalty-eyebrow">{isAccountPage ? 'PAZURI FISH CUSTOMER ACCOUNT' : 'PAZURI FISH CUSTOMER REWARDS'}</p>
              <h1 className="loyalty-hero-title">{isAccountPage ? 'Your Pazuri Fish Account' : 'Pazuri Rewards'}</h1>
              <p className="loyalty-hero-subtitle">
                {isAccountPage
                  ? 'Sign in or create an account to access your profile, previous orders, and rewards.'
                  : 'Earn points on your orders and use them as discounts at checkout.'}
              </p>
              
              <div className="loyalty-benefits">
                <div className="loyalty-benefit card">
                  <div className="loyalty-benefit__icon loyalty-benefit__icon--orange">
                    <Shield size={28} />
                  </div>
                  <p className="loyalty-benefit__title">
                    {loyaltySettings ? `1 Point = ${formatKsh(pointValueKes)}` : 'Reward points'}
                  </p>
                  <p className="loyalty-benefit__description">Simple, transparent value</p>
                </div>
                <div className="loyalty-benefit card">
                  <div className="loyalty-benefit__icon loyalty-benefit__icon--blue">
                    <TrendingUp size={28} />
                  </div>
                  <p className="loyalty-benefit__title">Earn on Every Purchase</p>
                  <p className="loyalty-benefit__description">Points are added to your account after eligible orders.</p>
                </div>
                  <div className="loyalty-benefit card">
                    <div className="loyalty-benefit__icon loyalty-benefit__icon--blue">
                      <Wallet size={28} />
                    </div>
                    <p className="loyalty-benefit__title">Prepaid Account</p>
                    <p className="loyalty-benefit__description">Use your available balance for eligible orders.</p>
                  </div>
              </div>
              
              <div className="loyalty-cta-buttons">
                <Button variant="primary" size="lg" onClick={() => { setPinMode('login'); setShowPinModal(true); }}>
                  <Gift size={20} /> {isAccountPage ? 'Log in' : 'Login to Loyalty'}
                </Button>
                <Button variant="secondary" size="lg" onClick={() => { setPinMode('register'); setShowPinModal(true); }}>
                  <Plus size={20} /> {isAccountPage ? 'Create account' : 'Join Now'}
                </Button>
              </div>
            </div>
          </div>
          )
        ) : (
          <div className="loyalty-dashboard-v2">
            <div className="loyalty-header-card loyalty-profile-card">
              <div className="loyalty-header-info loyalty-profile-row">
                <div className="loyalty-avatar">
                  {customer?.full_name?.charAt(0).toUpperCase() || 'U'}
                </div>
                <div>
                  <p className="loyalty-eyebrow">{isAccountPage ? 'WELCOME BACK · CUSTOMER ACCOUNT' : 'PAZURI REWARDS'}</p>
                  <h1 className="loyalty-profile-name">
                    {customer?.full_name || 'Customer'}
                  </h1>
                  <p className="phone-number loyalty-profile-phone">{formatKenyanPhone(customer?.phone || '')}</p>
                  {customer?.email && <p className="loyalty-profile-email">{customer.email}</p>}
                </div>
              </div>
              
              {isRewardsPage ? (
                <div className="loyalty-tab-panel">
                  <div className="loyalty-overview-card loyalty-overview-card--points">
                    <div className="loyalty-overview-card__main">
                      <p className="loyalty-overview-card__label">Available points</p>
                      <strong className="loyalty-overview-card__amount numeric-text">
                        {loyaltyAccount ? loyaltyAccount.available_points.toLocaleString() : '—'}
                        <span> points</span>
                      </strong>
                      <p className="loyalty-overview-card__description">Use your points as a discount on a future order at checkout.</p>
                    </div>
                    <div className="loyalty-overview-card__value">
                      <span>Estimated value</span>
                      <strong className="numeric-text">{loyaltyAccount ? formatKsh(monetaryValue) : '—'}</strong>
                      <small>{formatKsh(pointValueKes)} value per point</small>
                    </div>
                    <Gift className="loyalty-overview-card__watermark" size={112} aria-hidden="true" />
                  </div>

                  <nav className="loyalty-shortcut-grid" aria-label="Rewards shortcuts">
                    <Link className="loyalty-shortcut" to="/shop">
                      <span className="loyalty-shortcut__icon loyalty-shortcut__icon--orange"><ShoppingBag size={20} /></span>
                      <span className="loyalty-shortcut__text"><strong>Shop &amp; redeem</strong><small>Use points at checkout</small></span>
                      <ChevronRight className="loyalty-shortcut__arrow" size={18} aria-hidden="true" />
                    </Link>
                    <a className="loyalty-shortcut" href="#loyalty-transactions">
                      <span className="loyalty-shortcut__icon loyalty-shortcut__icon--blue"><History size={20} /></span>
                      <span className="loyalty-shortcut__text"><strong>Points history</strong><small>Review your activity</small></span>
                      <ChevronRight className="loyalty-shortcut__arrow" size={18} aria-hidden="true" />
                    </a>
                    <Link className="loyalty-shortcut" to="/account">
                      <span className="loyalty-shortcut__icon loyalty-shortcut__icon--blue"><Wallet size={20} /></span>
                      <span className="loyalty-shortcut__text"><strong>Customer account</strong><small>View wallet and orders</small></span>
                      <ChevronRight className="loyalty-shortcut__arrow" size={18} aria-hidden="true" />
                    </Link>
                  </nav>
                </div>
              ) : (
                <div className="loyalty-tab-panel">
                  {walletError && <p className="form-error" role="alert">{walletError}</p>}
                  <div className="loyalty-overview-card loyalty-overview-card--wallet">
                    <div className="loyalty-overview-card__main">
                      <p className="loyalty-overview-card__label">Available wallet balance</p>
                      <strong className="loyalty-overview-card__amount numeric-text">
                        {balanceVisible
                          ? walletAccount ? formatKsh(walletAccount.balance) : walletLoading ? 'Loading…' : '—'
                          : '••••••'}
                      </strong>
                      <button
                        type="button"
                        className="loyalty-balance-toggle"
                        onClick={() => setBalanceVisible((visible) => !visible)}
                        aria-label={balanceVisible ? 'Hide wallet balance' : 'Show wallet balance'}
                      >
                        {balanceVisible ? <EyeOff size={16} /> : <Eye size={16} />}
                        {balanceVisible ? 'Hide balance' : 'Show balance'}
                      </button>
                      <p className="loyalty-overview-card__description">Use your wallet balance to pay for eligible orders at checkout.</p>
                    </div>
                    <Wallet className="loyalty-overview-card__watermark" size={112} aria-hidden="true" />
                  </div>

                  <nav className="loyalty-shortcut-grid" aria-label="Wallet shortcuts">
                    <Link className="loyalty-shortcut" to="/shop">
                      <span className="loyalty-shortcut__icon loyalty-shortcut__icon--orange"><ShoppingBag size={20} /></span>
                      <span className="loyalty-shortcut__text"><strong>Shop fresh fish</strong><small>Pay at checkout</small></span>
                      <ChevronRight className="loyalty-shortcut__arrow" size={18} aria-hidden="true" />
                    </Link>
                    <a className="loyalty-shortcut" href="#wallet-transactions">
                      <span className="loyalty-shortcut__icon loyalty-shortcut__icon--blue"><History size={20} /></span>
                      <span className="loyalty-shortcut__text"><strong>Wallet activity</strong><small>Review transactions</small></span>
                      <ChevronRight className="loyalty-shortcut__arrow" size={18} aria-hidden="true" />
                    </a>
                    <Link className="loyalty-shortcut" to="/loyalty">
                      <span className="loyalty-shortcut__icon loyalty-shortcut__icon--blue"><Gift size={20} /></span>
                      <span className="loyalty-shortcut__text"><strong>Rewards points</strong><small>See your points balance</small></span>
                      <ChevronRight className="loyalty-shortcut__arrow" size={18} aria-hidden="true" />
                    </Link>
                  </nav>

                  <div className="loyalty-metrics-grid loyalty-metrics-grid--wallet">
                    <LoyaltyMetricCard
                      icon={<Upload size={23} />}
                      label="Total deposited"
                      value={walletAccount ? formatKsh(walletAccount.total_deposited) : walletLoading ? 'Loading…' : '—'}
                      detail="Approved wallet deposits"
                      tone="blue"
                    />
                    <LoyaltyMetricCard
                      icon={<CreditCard size={23} />}
                      label="Total spent"
                      value={walletAccount ? formatKsh(walletAccount.total_spent) : walletLoading ? 'Loading…' : '—'}
                      detail="Wallet payments"
                      tone="orange"
                    />
                  </div>
                </div>
              )}
            </div>

            {isAccountPage && <Section className="loyalty-dashboard-section loyalty-dashboard-section--settings">
              <PageHeader title="Account settings" subtitle="Your customer profile and sign-in details" kicker="Profile & security" />
              <div className="loyalty-account-settings-grid">
                <div>
                  <span>Mobile number</span>
                  <strong>{formatKenyanPhone(customer?.phone || '')}</strong>
                </div>
                {customer?.email ? (
                  <div>
                    <span>Email address</span>
                    <strong>{customer.email}</strong>
                  </div>
                ) : null}
                <div>
                  <span>Sign-in security</span>
                  <strong><Shield size={16} aria-hidden="true" /> Protected by your four-digit PIN</strong>
                </div>
                <Link to="/forgot-password">Need help with your PIN?</Link>
              </div>
            </Section>}

            {isAccountPage && <div id="customer-orders">
              <Section className="loyalty-dashboard-section loyalty-dashboard-section--orders">
                <PageHeader title="Your previous orders" subtitle="Orders associated with your verified mobile number" kicker="Order history" />
                {ordersLoading ? (
                  <LoadingState message="Loading your orders…" />
                ) : ordersError ? (
                  <p className="form-error" role="alert">{ordersError}</p>
                ) : customerOrders.length === 0 ? (
                  <EmptyState title="No orders yet" message="Your online order history will appear here." />
                ) : (
                  <div className="loyalty-table-wrap">
                    <Table
                      columns={[
                        { key: 'order', header: 'Order', render: (order: Order) => <Link to={`/track/${encodeURIComponent(order.tracking_number || order.order_number)}`}>{order.order_number}</Link> },
                        { key: 'date', header: 'Date', render: (order: Order) => order.created_at ? new Date(order.created_at).toLocaleString() : '—' },
                        { key: 'status', header: 'Status', render: (order: Order) => order.order_status },
                        { key: 'payment', header: 'Payment', render: (order: Order) => order.payment_status },
                        { key: 'total', header: 'Total', render: (order: Order) => formatKsh(order.total) },
                      ]}
                      data={customerOrders}
                      keyField="id"
                    />
                  </div>
                )}
              </Section>
            </div>}

            {isRewardsPage && (
              <>
                <Section className="loyalty-dashboard-section loyalty-dashboard-section--stats">
                  <PageHeader title="Your rewards activity" subtitle="Points earned and redeemed" kicker="Overview" />
                  <div className="loyalty-metrics-grid">
                    <LoyaltyMetricCard
                      icon={<TrendingUp size={23} />}
                      label="Points earned"
                      value={loyaltyAccount ? loyaltyAccount.total_earned.toLocaleString() : '—'}
                      detail="Earned from eligible purchases"
                      tone="blue"
                    />
                    <LoyaltyMetricCard
                      icon={<CreditCard size={23} />}
                      label="Points redeemed"
                      value={loyaltyAccount ? loyaltyAccount.total_redeemed.toLocaleString() : '—'}
                      detail={loyaltyAccount ? `${formatKsh(loyaltyAccount.total_redeemed * pointValueKes)} redeemed at checkout` : '—'}
                      tone="orange"
                    />
                  </div>
                </Section>

                <Section className="loyalty-dashboard-section loyalty-dashboard-section--transactions">
                  <PageHeader title="Loyalty Transactions" subtitle="Your points history" kicker="Activity" />
                  <div id="loyalty-transactions" className="loyalty-table-wrap loyalty-table-wrap--points">
                  {loyaltyLoading ? (
                    <LoadingState message="Loading transactions…" />
                  ) : loyaltyTransactions.length === 0 ? (
                    <EmptyState title="No transactions yet" message="Your points activity will appear here" />
                  ) : (
                    <Table
                      columns={[
                        { key: 'date', header: 'Date', width: '150px', render: (t: LoyaltyTransaction) => new Date(t.created_at).toLocaleString() },
                        { key: 'type', header: 'Type', width: '140px', render: (t: LoyaltyTransaction) => (
                          <Badge variant={
                            t.transaction_type === 'earned' ? 'success' :
                            t.transaction_type === 'redeemed' ? 'warning' :
                            'primary'
                          }>{t.transaction_type}</Badge>
                        )},
                        { key: 'points', header: 'Points', width: '100px', render: (t: LoyaltyTransaction) => {
                            const isPositive = t.points > 0
                            return (
                              <span className={`numeric-text loyalty-transaction-amount ${isPositive ? 'is-positive' : 'is-negative'}`}>
                                {isPositive ? '+' : ''}{t.points.toLocaleString()}
                              </span>
                            )
                          }},
                        { key: 'balance', header: 'Balance', width: '100px', render: (t: LoyaltyTransaction) => <span className="numeric-text">{t.balance_after.toLocaleString()}</span> },
                        { key: 'value', header: 'KSh Value', width: '120px', render: (t: LoyaltyTransaction) => {
                            const isPositive = t.points > 0
                            return (
                              <span className={`numeric-text loyalty-transaction-amount ${isPositive ? 'is-positive' : 'is-negative'}`}>
                                {isPositive ? '+' : ''}{formatKsh(Math.abs(t.points) * pointValueKes)}
                              </span>
                            )
                          }},
                        { key: 'description', header: 'Description', render: (t: LoyaltyTransaction) => t.description || '—' },
                      ]}
                      data={loyaltyTransactions}
                      keyField="id"
                      loading={loyaltyLoading}
                      emptyMessage="No transactions found"
                      striped
                      hoverable
                    />
                  )}
                  {loyaltyTransactions.length >= 20 && (
                    <div className="flex justify-center gap-2 mt-6">
                      <Button variant="secondary" size="sm" disabled={loyaltyPage === 1} onClick={() => setLoyaltyPage(p => p - 1)}><ChevronLeft size={18} /></Button>
                      <span className="flex items-center text-tertiary">Page {loyaltyPage}</span>
                      <Button variant="secondary" size="sm" onClick={() => setLoyaltyPage(p => p + 1)}><ChevronRight size={18} /></Button>
                    </div>
                  )}
                  </div>
                </Section>

                <Section className="loyalty-dashboard-section loyalty-dashboard-section--how-it-works">
                  <PageHeader title="How It Works" kicker="Rewards Program" />
                  <div className="loyalty-info-grid">
                    <Card className="loyalty-info-card">
                      <div className="loyalty-info-card__icon loyalty-info-card__icon--blue">
                        <Gift size={32} />
                      </div>
                      <h3>Earn points</h3>
                      <p>{earningsRule} Points are awarded on the net amount after discounts.</p>
                    </Card>
                    <Card className="loyalty-info-card">
                      <div className="loyalty-info-card__icon loyalty-info-card__icon--orange">
                        <Shield size={32} />
                      </div>
                      <h3>Points value</h3>
                      <p>Each point is worth {formatKsh(pointValueKes)}. Points are applied as a discount on future orders.</p>
                    </Card>
                    <Card className="loyalty-info-card">
                      <div className="loyalty-info-card__icon loyalty-info-card__icon--blue">
                        <CreditCard size={32} />
                      </div>
                      <h3>Redeem at checkout</h3>
                      <p>Use your points to discount future orders at checkout. Minimum redemption is {loyaltySettings ? minimumRedemption.toLocaleString() : '—'} points.</p>
                    </Card>
                    <Card className="loyalty-info-card">
                      <div className="loyalty-info-card__icon loyalty-info-card__icon--orange">
                        <Clock size={32} />
                      </div>
                      <h3>Points expiry</h3>
                      <p>Points expire after {loyaltySettings ? Number(loyaltySettings.points_expire_days).toLocaleString() : '—'} days.</p>
                    </Card>
                    <Card className="loyalty-info-card">
                      <div className="loyalty-info-card__icon loyalty-info-card__icon--blue">
                        <Shield size={32} />
                      </div>
                      <h3>Redemption limit</h3>
                      <p>Up to {loyaltySettings ? Number(loyaltySettings.max_redemption_percent).toLocaleString() : '—'}% of an eligible order can be covered by points.</p>
                    </Card>
                  </div>
                </Section>
              </>
            )}

            {isAccountPage && (
              <>
                <Section className="loyalty-dashboard-section loyalty-dashboard-section--transactions">
                  <PageHeader title="Wallet Transactions" subtitle="Complete transaction history" kicker="Activity" />
                  <div id="wallet-transactions" className="loyalty-table-wrap loyalty-table-wrap--wallet">
                  {walletLoading ? (
                    <LoadingState message="Loading transactions…" />
                  ) : walletTransactions.length === 0 ? (
                    <EmptyState title="No transactions yet" message="Your wallet activity will appear here" />
                  ) : (
                    <Table
                      columns={[
                        { key: 'date', header: 'Date', width: '150px', render: (t: WalletTransaction) => new Date(t.created_at).toLocaleString() },
                        { key: 'type', header: 'Type', width: '160px', render: (t: WalletTransaction) => {
                            const typeLabels: Record<string, string> = {
                              'recharge_approved': 'Wallet Deposit',
                              'recharge_pending': 'Pending Deposit',
                              'recharge_rejected': 'Rejected Deposit',
                              'purchase_deduction': 'Purchase',
                              'refund': 'Refund',
                              'adjustment': 'Adjustment',
                            }
                            return <Badge variant={
                              t.transaction_type === 'recharge_approved' ? 'success' :
                              t.transaction_type === 'purchase_deduction' ? 'warning' :
                              t.transaction_type === 'recharge_rejected' ? 'error' :
                              'primary'
                            }>{typeLabels[t.transaction_type] || t.transaction_type}</Badge>
                          }},
                        { key: 'amount', header: 'Amount', width: '120px', render: (t: WalletTransaction) => {
                            const isPositive = t.amount > 0
                            return (
                              <span className={`numeric-text loyalty-transaction-amount ${isPositive ? 'is-positive' : 'is-negative'}`}>
                                {isPositive ? '+' : ''}{formatKsh(Math.abs(t.amount))}
                              </span>
                            )
                          }},
                        { key: 'balance', header: 'Balance', width: '120px', render: (t: WalletTransaction) => <span className="numeric-text">{formatKsh(t.balance_after)}</span> },
                        { key: 'description', header: 'Description', render: (t: WalletTransaction) => t.description || '—' },
                        { key: 'status', header: 'Status', width: '120px', render: (t: WalletTransaction) => {
                          const status = (t.status || '').toLowerCase()
                          const variant = ['completed', 'approved', 'success', 'succeeded'].includes(status)
                            ? 'success'
                            : ['rejected', 'failed'].includes(status)
                              ? 'error'
                              : 'primary'
                          return <Badge variant={variant}>{t.status || '—'}</Badge>
                        }},
                      ]}
                      data={walletTransactions}
                      keyField="id"
                      loading={walletLoading}
                      emptyMessage="No transactions found"
                      striped
                      hoverable
                    />
                  )}
                  {walletTransactions.length >= 20 && (
                    <div className="flex justify-center gap-2 mt-6">
                      <Button variant="secondary" size="sm" disabled={walletPage === 1} onClick={() => setWalletPage(p => p - 1)}><ChevronLeft size={18} /></Button>
                      <span className="flex items-center text-tertiary">Page {walletPage}</span>
                      <Button variant="secondary" size="sm" onClick={() => setWalletPage(p => p + 1)}><ChevronRight size={18} /></Button>
                    </div>
                  )}
                  </div>
                </Section>
              </>
            )}
          </div>
        )}
      </main>

      {/* PIN Modal */}
      <Modal
        isOpen={showPinModal}
        onClose={() => {
          setShowPinModal(false)
          setPinForm({ fullName: '', email: '', phone: '', pin: '', confirmPin: '' })
          setError('')
          if (isCustomerAuthRoute) navigate('/account')
        }}
        title={pinMode === 'register' ? 'Create your account' : 'Welcome back'}
        size="md"
      >
        <div className="loyalty-pin-modal">
          <div className="loyalty-pin-tabs">
            <button
              type="button"
              className={pinMode === 'login' ? 'active' : ''}
              onClick={() => { setPinMode('login'); setError(''); setPinForm({ fullName: '', email: '', phone: '', pin: '', confirmPin: '' }); if (isCustomerAuthRoute) navigate('/login'); }}
            >
              Login
            </button>
            <button
              type="button"
              className={pinMode === 'register' ? 'active' : ''}
              onClick={() => { setPinMode('register'); setError(''); setPinForm({ fullName: '', email: '', phone: '', pin: '', confirmPin: '' }); if (isCustomerAuthRoute) navigate('/register'); }}
            >
              Register
            </button>
          </div>

          {error && (
            <div 
              className="alert alert-error" 
              role="alert" 
              aria-live="assertive"
              aria-atomic="true"
              style={{ 
                display: 'flex', 
                alignItems: 'center', 
                gap: 'var(--space-3)', 
                padding: 'var(--space-4)', 
                borderRadius: 'var(--radius-lg)',
                marginBottom: 'var(--space-6)',
                background: 'var(--color-error-light)',
                border: '1px solid var(--color-error)',
                color: 'var(--color-error)'
              }}
            >
              <AlertCircle size={20} />
              <span>{error}</span>
            </div>
          )}

          {pinMode === 'login' && (
            <form onSubmit={(e) => { e.preventDefault(); handleLogin(e); }} className="loyalty-pin-form">
              <div className="form-group">
                <label className="form-label" htmlFor="loyalty-login-phone">Phone Number</label>
                <div className="loyalty-phone-entry">
                  <span className="loyalty-phone-prefix" aria-hidden="true">🇰🇪 +254</span>
                  <Input
                    id="loyalty-login-phone"
                    type="tel"
                    name="phone"
                    placeholder="7XX XXX XXX"
                    value={pinForm.phone}
                    onChange={handlePinInput}
                    required
                    inputMode="numeric"
                    autoComplete="tel"
                  />
                </div>
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="loyalty-login-pin">4-Digit PIN</label>
                <div className="relative">
                  <Input
                    id="loyalty-login-pin"
                    type={showPin ? 'text' : 'password'}
                    name="pin"
                    placeholder="••••"
                    value={pinForm.pin}
                    onChange={handlePinInput}
                    required
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={4}
                    style={{ letterSpacing: '0.5em', textAlign: 'center' }}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPin(!showPin)}
                    aria-label={showPin ? 'Hide PIN' : 'Show PIN'}
                    className="pin-toggle loyalty-pin-toggle"
                  >
                    {showPin ? <Eye size={20} /> : <EyeOff size={20} />}
                  </button>
                </div>
              </div>
              <Button type="submit" className="w-full mt-4" size="lg" loading={loading}>
                <Gift size={20} /> Login
              </Button>
              <p className="loyalty-auth-help-link"><Link to="/forgot-password">Forgot your PIN?</Link></p>
            </form>
          )}

          {pinMode === 'register' && (
            <form onSubmit={(e) => { e.preventDefault(); handleRegister(e); }} className="loyalty-pin-form">
              <div className="form-group">
                <label className="form-label" htmlFor="loyalty-register-name">Full Name</label>
                <Input
                  id="loyalty-register-name"
                  type="text"
                  name="fullName"
                  placeholder="Enter your full name"
                  value={pinForm.fullName}
                  onChange={(e) => setPinForm(prev => ({ ...prev, fullName: e.target.value }))}
                  required
                  autoComplete="name"
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="loyalty-register-email">Email Address (optional)</label>
                <Input
                  id="loyalty-register-email"
                  type="email"
                  name="email"
                  placeholder="you@example.com"
                  value={pinForm.email}
                  onChange={handlePinInput}
                  autoComplete="email"
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="loyalty-register-phone">Phone Number</label>
                <div className="loyalty-phone-entry">
                  <span className="loyalty-phone-prefix" aria-hidden="true">🇰🇪 +254</span>
                  <Input
                    id="loyalty-register-phone"
                    type="tel"
                    name="phone"
                    placeholder="7XX XXX XXX"
                    value={pinForm.phone}
                    onChange={handlePinInput}
                    required
                    inputMode="numeric"
                    autoComplete="tel"
                  />
                </div>
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="loyalty-register-pin">Create 4-Digit PIN</label>
                <div className="relative">
                  <Input
                    id="loyalty-register-pin"
                    type={showPin ? 'text' : 'password'}
                    name="pin"
                    placeholder="••••"
                    value={pinForm.pin}
                    onChange={handlePinInput}
                    required
                    inputMode="numeric"
                    autoComplete="new-password"
                    maxLength={4}
                    style={{ letterSpacing: '0.5em', textAlign: 'center' }}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPin(!showPin)}
                    aria-label={showPin ? 'Hide PIN' : 'Show PIN'}
                    className="pin-toggle loyalty-pin-toggle"
                  >
                    {showPin ? <Eye size={20} /> : <EyeOff size={20} />}
                  </button>
                </div>
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="loyalty-register-confirm-pin">Confirm PIN</label>
                <div className="relative">
                  <Input
                    id="loyalty-register-confirm-pin"
                    type={showPin ? 'text' : 'password'}
                    name="confirmPin"
                    placeholder="••••"
                    value={pinForm.confirmPin}
                    onChange={handlePinInput}
                    required
                    inputMode="numeric"
                    autoComplete="new-password"
                    maxLength={4}
                    style={{ letterSpacing: '0.5em', textAlign: 'center' }}
                  />
                </div>
              </div>
              <label className="loyalty-privacy-consent">
                <input
                  type="checkbox"
                  required
                  checked={privacyAccepted}
                  onChange={(event) => setPrivacyAccepted(event.target.checked)}
                />
                <span>By registering, I have read the <Link to="/terms-and-conditions">Terms &amp; Conditions</Link> and agree to the handling of my information described in the <Link to="/privacy-policy">Privacy Policy</Link>.</span>
              </label>
              <Button type="submit" className="w-full mt-4" size="lg" loading={loading}>
                <Plus size={20} /> Create Account
              </Button>
            </form>
          )}
        </div>
      </Modal>

    </div>
  )
}