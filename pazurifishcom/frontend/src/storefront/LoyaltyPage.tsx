import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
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
  DollarSign,
  Users,
  CreditCard,
  History,
  RefreshCw,
  Bell,
  EyeOff,
  AlertCircle,
  CheckCircle,
  Wallet,
  PlusCircle,
  MinusCircle,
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
import { customerApi, loyaltyApi, walletApi, formatKsh, type LoyaltyAccount, type LoyaltySettings, type LoyaltyTransaction, type WalletAccount, type WalletTransaction, type RechargeRequest } from './shared'
import { formatKenyanPhone, toKenyanNationalInput } from '../lib/phone'
import { Button, Input, Badge, Modal, LoadingState, EmptyState, PageHeader, Card, Section, Table, Tabs, TabList, TabTrigger, TabContent } from '../components/SharedComponents'
import PazuriBrand from '../components/PazuriBrand/PazuriBrand'

export default function LoyaltyPage() {
  const navigate = useNavigate()
  const [loyaltyToken, setLoyaltyToken] = useState<string | null>(() => localStorage.getItem('pazuri-loyalty-token'))
  const [customer, setCustomer] = useState<any>(null)
  const [loyaltyAccount, setLoyaltyAccount] = useState<LoyaltyAccount | null>(null)
  const [loyaltySettings, setLoyaltySettings] = useState<LoyaltySettings | null>(null)
  const [loyaltyTransactions, setLoyaltyTransactions] = useState<LoyaltyTransaction[]>([])
  const [walletAccount, setWalletAccount] = useState<WalletAccount | null>(null)
  const [walletTransactions, setWalletTransactions] = useState<WalletTransaction[]>([])
  const [rechargeHistory, setRechargeHistory] = useState<RechargeRequest[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [showPinModal, setShowPinModal] = useState(false)
  const [pinMode, setPinMode] = useState<'register' | 'login'>('login')
  const [pinForm, setPinForm] = useState({
    fullName: '',
    phone: '',
    pin: '',
    confirmPin: '',
  })
  const [showPin, setShowPin] = useState(false)
  const [activeSection, setActiveSection] = useState<'loyalty' | 'recharge'>('loyalty')
  const [loyaltyPage, setLoyaltyPage] = useState(1)
  const [loyaltyLoading, setLoyaltyLoading] = useState(false)
  const [walletPage, setWalletPage] = useState(1)
  const [walletLoading, setWalletLoading] = useState(false)
  const [rechargePage, setRechargePage] = useState(1)
  const [rechargeLoading, setRechargeLoading] = useState(false)
  const [showRechargeModal, setShowRechargeModal] = useState(false)
  const [rechargeForm, setRechargeForm] = useState({
    amount: '',
    payment_reference: '',
    payment_method: 'M-Pesa',
  })

  const handlePinInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target
    const digitsOnly = value.replace(/\D/g, '')
    const nextValue = name === 'phone' ? toKenyanNationalInput(value) : digitsOnly.slice(0, 4)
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
    try {
      const [walletRes, txRes, rechargeRes] = await Promise.allSettled([
        walletApi.getBalance(loyaltyToken),
        walletApi.getTransactions(loyaltyToken, walletPage, 20),
        walletApi.getRechargeHistory(loyaltyToken, rechargePage, 20),
      ])
      if (walletRes.status === 'fulfilled') setWalletAccount(walletRes.value.wallet)
      if (txRes.status === 'fulfilled') setWalletTransactions(txRes.value.transactions)
      if (rechargeRes.status === 'fulfilled') setRechargeHistory(rechargeRes.value.recharges)
    } catch (err) {
      console.error('Failed to load wallet data:', err)
    } finally {
      setWalletLoading(false)
    }
  }

  useEffect(() => {
    loadAccount()
    loadSettings()
  }, [loyaltyToken])

  useEffect(() => {
    if (loyaltyToken && loyaltyAccount) {
      loadLoyaltyTransactions()
    }
  }, [loyaltyToken, loyaltyAccount, loyaltyPage])

  useEffect(() => {
    if (loyaltyToken) {
      loadWalletData()
    }
  }, [loyaltyToken, walletPage, rechargePage])

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const { token, customer: customerData, loyalty } = await customerApi.login(pinForm.phone, pinForm.pin)
      localStorage.setItem('pazuri-loyalty-token', token)
      setLoyaltyToken(token)
      setCustomer(customerData)
      setLoyaltyAccount(loyalty)
      setShowPinModal(false)
      setPinForm({ fullName: '', phone: '', pin: '', confirmPin: '' })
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
      const { token, customer: customerData, loyalty } = await customerApi.register(pinForm.fullName, pinForm.phone, pinForm.pin, pinForm.confirmPin)
      localStorage.setItem('pazuri-loyalty-token', token)
      setLoyaltyToken(token)
      setCustomer(customerData)
      setLoyaltyAccount(loyalty)
      setShowPinModal(false)
      setPinForm({ fullName: '', phone: '', pin: '', confirmPin: '' })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed')
    } finally {
      setLoading(false)
    }
  }

  const handleLogout = () => {
    if (loyaltyToken) {
      customerApi.logout(loyaltyToken).catch(() => {})
    }
    localStorage.removeItem('pazuri-loyalty-token')
    setLoyaltyToken(null)
    setCustomer(null)
    setLoyaltyAccount(null)
    setWalletAccount(null)
    setWalletTransactions([])
    setRechargeHistory([])
  }

  const handleRechargeSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!loyaltyToken) return
    const amount = parseFloat(rechargeForm.amount)
    if (!amount || amount <= 0) {
      setError('Enter a valid amount')
      return
    }
    if (!rechargeForm.payment_reference.trim()) {
      setError('Payment reference is required')
      return
    }
    setError('')
    setLoading(true)
    try {
      await walletApi.createRechargeRequest(loyaltyToken, {
        amount,
        payment_reference: rechargeForm.payment_reference,
        payment_method: rechargeForm.payment_method,
      })
      setShowRechargeModal(false)
      setRechargeForm({ amount: '', payment_reference: '', payment_method: 'M-Pesa' })
      loadWalletData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit recharge request')
    } finally {
      setLoading(false)
    }
  }

  const pointValueKes = Number(loyaltySettings?.point_value_kes || 0)
  const pointsPerKes = Number(loyaltySettings?.points_per_kes || 0)
  const minimumRedemption = Number(loyaltySettings?.min_redemption_points || 0)
  const monetaryValue = loyaltyAccount ? loyaltyAccount.available_points * pointValueKes : 0

  return (
    <div className="loyalty-page" style={{ minHeight: '100vh', background: 'var(--color-surface)' }}>
      <header className="detail-topbar" style={{ position: 'sticky', top: 0, zIndex: 100, background: 'var(--color-white)', borderBottom: '1px solid var(--color-border-light)', padding: 'var(--space-4) var(--space-6)' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', maxWidth: 'var(--container-max)', margin: '0 auto' }}>
          <Link to="/" className="detail-topbar-home" aria-label="Pazuri Fish home" style={{ textDecoration: 'none' }}>
            <PazuriBrand iconSize={40} />
          </Link>
          <div className="detail-topbar-actions" style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
            {loyaltyToken ? (
              <>
                <Button variant="ghost" size="sm" onClick={() => setActiveSection('loyalty')}>
                  <History size={20} />
                </Button>
                <Button variant="ghost" size="sm" onClick={handleLogout}>
                  <LogOut size={20} />
                </Button>
              </>
            ) : (
              <Button variant="primary" size="sm" onClick={() => { setPinMode('login'); setShowPinModal(true); }}>
                <Gift size={20} /> Loyalty
              </Button>
            )}
          </div>
        </div>
      </header>

      <main className="loyalty-main" style={{ maxWidth: 'var(--container-max)', margin: '0 auto', padding: 'var(--space-8) var(--space-4)' }}>
        {!loyaltyToken ? (
          <div className="loyalty-landing" style={{ textAlign: 'center', maxWidth: '560px', margin: '0 auto' }}>
            <div className="loyalty-hero" style={{ padding: 'var(--space-12) 0' }}>
              <div className="loyalty-hero-icon" style={{ 
                width: '100px', 
                height: '100px', 
                borderRadius: '50%', 
                background: 'var(--color-primary-light)', 
                display: 'flex', 
                alignItems: 'center', 
                justifyContent: 'center', 
                margin: '0 auto var(--space-6)',
                color: 'var(--color-primary)'
              }}>
                <Gift size={48} />
              </div>
              <h1 className="loyalty-hero-title" style={{ 
                fontSize: 'var(--text-4xl)', 
                fontWeight: 'var(--font-weight-medium)', 
                color: 'var(--color-text-primary)', 
                marginBottom: 'var(--space-4)',
                letterSpacing: 'var(--tracking-tight)'
              }}>Pazuri Rewards</h1>
              <p className="loyalty-hero-subtitle" style={{ 
                fontSize: 'var(--text-lg)', 
                color: 'var(--color-text-secondary)', 
                marginBottom: 'var(--space-10)',
                lineHeight: 'var(--leading-relaxed)'
              }}>Join our loyalty program and earn points on every order</p>
              
              <div className="loyalty-benefits" style={{ 
                display: 'grid', 
                gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', 
                gap: 'var(--space-6)', 
                marginBottom: 'var(--space-10)' 
              }}>
                <div className="loyalty-benefit card" style={{ padding: 'var(--space-6)', textAlign: 'center' }}>
                  <div style={{ 
                    width: '56px', 
                    height: '56px', 
                    borderRadius: 'var(--radius-lg)', 
                    background: 'var(--color-success-light)', 
                    display: 'flex', 
                    alignItems: 'center', 
                    justifyContent: 'center', 
                    margin: '0 auto var(--space-4)',
                    color: 'var(--color-success)'
                  }}>
                    <Shield size={28} />
                  </div>
                  <p style={{ fontWeight: 'var(--font-weight-medium)', color: 'var(--color-text-primary)', marginBottom: 'var(--space-1)' }}>
                    {loyaltySettings ? `1 Point = ${formatKsh(pointValueKes)}` : 'Reward points'}
                  </p>
                  <p style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-tertiary)', margin: 0 }}>Simple, transparent value</p>
                </div>
                <div className="loyalty-benefit card" style={{ padding: 'var(--space-6)', textAlign: 'center' }}>
                  <div style={{ 
                    width: '56px', 
                    height: '56px', 
                    borderRadius: 'var(--radius-lg)', 
                    background: 'var(--color-primary-light)', 
                    display: 'flex', 
                    alignItems: 'center', 
                    justifyContent: 'center', 
                    margin: '0 auto var(--space-4)',
                    color: 'var(--color-primary)'
                  }}>
                    <TrendingUp size={28} />
                  </div>
                  <p style={{ fontWeight: 'var(--font-weight-medium)', color: 'var(--color-text-primary)', marginBottom: 'var(--space-1)' }}>Earn on Every Purchase</p>
                  <p style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-tertiary)', margin: 0 }}>Points awarded automatically</p>
                </div>
                <div className="loyalty-benefit card" style={{ padding: 'var(--space-6)', textAlign: 'center' }}>
                  <div style={{ 
                    width: '56px', 
                    height: '56px', 
                    borderRadius: 'var(--radius-lg)', 
                    background: 'var(--color-accent-light)', 
                    display: 'flex', 
                    alignItems: 'center', 
                    justifyContent: 'center', 
                    margin: '0 auto var(--space-4)',
                    color: 'var(--color-text-on-accent)'
                  }}>
                    <Wallet size={28} />
                  </div>
                  <p style={{ fontWeight: 'var(--font-weight-medium)', color: 'var(--color-text-primary)', marginBottom: 'var(--space-1)' }}>Recharge Wallet</p>
                  <p style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-tertiary)', margin: 0 }}>Preload funds for faster checkout</p>
                </div>
              </div>
              
              <div className="loyalty-cta-buttons" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)', alignItems: 'center' }}>
                <Button variant="primary" size="lg" onClick={() => { setPinMode('login'); setShowPinModal(true); }} style={{ minWidth: '280px' }}>
                  <Gift size={20} /> Login to Loyalty
                </Button>
                <Button variant="secondary" size="lg" onClick={() => { setPinMode('register'); setShowPinModal(true); }} style={{ minWidth: '280px' }}>
                  <Plus size={20} /> Join Now
                </Button>
              </div>
            </div>
          </div>
        ) : (
          <div className="loyalty-dashboard" style={{ width: '100%', maxWidth: '900px', margin: '0 auto' }}>
            <div className="loyalty-header-card card" style={{ padding: 'var(--space-6)', marginBottom: 'var(--space-8)' }}>
              <div className="loyalty-header-info" style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-4)' }}>
                <div className="loyalty-avatar" style={{ 
                  width: '56px', 
                  height: '56px', 
                  borderRadius: '50%', 
                  background: 'var(--color-primary-light)', 
                  color: 'var(--color-primary)', 
                  display: 'flex', 
                  alignItems: 'center', 
                  justifyContent: 'center', 
                  fontSize: 'var(--text-2xl)', 
                  fontWeight: 'var(--font-weight-semibold)',
                  flexShrink: 0
                }}>
                  {customer?.full_name?.charAt(0).toUpperCase() || 'U'}
                </div>
                <div>
                  <h2 style={{ margin: '0 0 var(--space-1)', fontSize: 'var(--text-xl)', fontWeight: 'var(--font-weight-medium)', color: 'var(--color-text-primary)' }}>
                    {customer?.full_name || 'Customer'}
                  </h2>
                  <p className="phone-number" style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--color-text-tertiary)' }}>{formatKenyanPhone(customer?.phone || '')}</p>
                </div>
              </div>
              
              <Tabs value={activeSection} onValueChange={setActiveSection} style={{ marginTop: 'var(--space-6)' }}>
                <TabList style={{ display: 'flex', gap: 'var(--space-2)', borderBottom: '1px solid var(--color-border-light)', paddingBottom: 'var(--space-2)' }}>
                  <TabTrigger value="loyalty" style={{ 
                    padding: 'var(--space-3) var(--space-6)', 
                    border: 'none', 
                    background: 'transparent', 
                    color: activeSection === 'loyalty' ? 'var(--color-primary)' : 'var(--color-text-tertiary)',
                    fontWeight: 'var(--font-weight-medium)',
                    fontSize: 'var(--text-base)',
                    borderBottom: activeSection === 'loyalty' ? '2px solid var(--color-primary)' : '2px solid transparent',
                    marginBottom: '-1px',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 'var(--space-2)'
                  }}>
                    <Gift size={20} />
                    <span>Loyalty Points</span>
                    {loyaltyAccount && (
                      <span style={{ 
                        background: 'var(--color-primary-light)', 
                        color: 'var(--color-primary)', 
                        borderRadius: 'var(--radius-full)', 
                        padding: '2px 8px', 
                        fontSize: 'var(--text-xs)',
                        fontWeight: 'var(--font-weight-semibold)'
                      }}>
                        {loyaltyAccount.available_points.toLocaleString()}
                      </span>
                    )}
                  </TabTrigger>
                  <TabTrigger value="recharge" style={{ 
                    padding: 'var(--space-3) var(--space-6)', 
                    border: 'none', 
                    background: 'transparent', 
                    color: activeSection === 'recharge' ? 'var(--color-primary)' : 'var(--color-text-tertiary)',
                    fontWeight: 'var(--font-weight-medium)',
                    fontSize: 'var(--text-base)',
                    borderBottom: activeSection === 'recharge' ? '2px solid var(--color-primary)' : '2px solid transparent',
                    marginBottom: '-1px',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 'var(--space-2)'
                  }}>
                    <Wallet size={20} />
                    <span>Recharge Wallet</span>
                    {walletAccount && (
                      <span style={{ 
                        background: 'var(--color-accent-light)', 
                        color: 'var(--color-text-on-accent)', 
                        borderRadius: 'var(--radius-full)', 
                        padding: '2px 8px', 
                        fontSize: 'var(--text-xs)',
                        fontWeight: 'var(--font-weight-semibold)'
                      }}>
                        {formatKsh(walletAccount.balance)}
                      </span>
                    )}
                  </TabTrigger>
                </TabList>
                
                <TabContent value="loyalty">
                  <div className="loyalty-points-display" style={{ 
                    marginTop: 'var(--space-6)', 
                    paddingTop: 'var(--space-6)', 
                    borderTop: '1px solid var(--color-border-light)',
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
                    gap: 'var(--space-6)',
                  }}>
                    <div style={{ textAlign: 'center', padding: 'var(--space-4)', background: 'var(--color-primary-light)', borderRadius: 'var(--radius-lg)' }}>
                      <div className="loyalty-points-value numeric-text" style={{ 
                        fontSize: 'var(--text-4xl)', 
                        fontWeight: 'var(--font-weight-bold)', 
                        color: 'var(--color-primary)',
                        lineHeight: 'var(--leading-none)',
                        letterSpacing: 'var(--tracking-tighter)'
                      }}>{loyaltyAccount?.available_points?.toLocaleString() || 0}</div>
                      <div className="loyalty-points-label" style={{ 
                        fontSize: 'var(--text-sm)', 
                        color: 'var(--color-text-tertiary)', 
                        marginTop: 'var(--space-2)',
                        textTransform: 'uppercase',
                        letterSpacing: 'var(--tracking-wider)'
                      }}>Available Points</div>
                    </div>
                    <div style={{ textAlign: 'center', padding: 'var(--space-4)', background: 'var(--color-accent-light)', borderRadius: 'var(--radius-lg)' }}>
                      <div className="loyalty-monetary-value numeric-text" style={{ 
                        fontSize: 'var(--text-4xl)', 
                        fontWeight: 'var(--font-weight-bold)', 
                        color: 'var(--color-text-on-accent)',
                        lineHeight: 'var(--leading-none)',
                        letterSpacing: 'var(--tracking-tighter)'
                      }}>{formatKsh(monetaryValue)}</div>
                      <div className="loyalty-points-label" style={{ 
                        fontSize: 'var(--text-sm)', 
                        color: 'var(--color-text-tertiary)', 
                        marginTop: 'var(--space-2)',
                        textTransform: 'uppercase',
                        letterSpacing: 'var(--tracking-wider)'
                      }}>Monetary Value</div>
                    </div>
                    <div style={{ textAlign: 'center', padding: 'var(--space-4)', background: 'var(--color-success-light)', borderRadius: 'var(--radius-lg)' }}>
                      <div className="loyalty-points-value numeric-text" style={{ 
                        fontSize: 'var(--text-4xl)', 
                        fontWeight: 'var(--font-weight-bold)', 
                        color: 'var(--color-success)',
                        lineHeight: 'var(--leading-none)',
                        letterSpacing: 'var(--tracking-tighter)'
                      }}>{formatKsh(pointValueKes)}</div>
                      <div className="loyalty-points-label" style={{ 
                        fontSize: 'var(--text-sm)', 
                        color: 'var(--color-text-tertiary)', 
                        marginTop: 'var(--space-2)',
                        textTransform: 'uppercase',
                        letterSpacing: 'var(--tracking-wider)'
                      }}>Value per Point</div>
                    </div>
                  </div>
                </TabContent>
                
                <TabContent value="recharge">
                  <div className="recharge-balance-display" style={{ 
                    marginTop: 'var(--space-6)', 
                    paddingTop: 'var(--space-6)', 
                    borderTop: '1px solid var(--color-border-light)',
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
                    gap: 'var(--space-6)',
                  }}>
                    <div style={{ textAlign: 'center', padding: 'var(--space-6)', background: 'var(--color-accent-light)', borderRadius: 'var(--radius-xl)' }}>
                      <div className="wallet-balance-value numeric-text" style={{ 
                        fontSize: 'var(--text-5xl)', 
                        fontWeight: 'var(--font-weight-bold)', 
                        color: 'var(--color-text-on-accent)',
                        lineHeight: 'var(--leading-none)',
                        letterSpacing: 'var(--tracking-tighter)'
                      }}>{walletAccount ? formatKsh(walletAccount.balance) : 'KSh 0'}</div>
                      <div className="wallet-balance-label" style={{ 
                        fontSize: 'var(--text-sm)', 
                        color: 'var(--color-text-tertiary)', 
                        marginTop: 'var(--space-2)',
                        textTransform: 'uppercase',
                        letterSpacing: 'var(--tracking-wider)'
                      }}>Available Balance</div>
                      <Button variant="secondary" size="sm" onClick={() => setShowRechargeModal(true)} style={{ marginTop: 'var(--space-4)' }}>
                        <PlusCircle size={18} /> Recharge
                      </Button>
                    </div>
                    <div style={{ textAlign: 'center', padding: 'var(--space-6)', background: 'var(--color-success-light)', borderRadius: 'var(--radius-xl)' }}>
                      <div className="wallet-total-deposited numeric-text" style={{ 
                        fontSize: 'var(--text-3xl)', 
                        fontWeight: 'var(--font-weight-semibold)', 
                        color: 'var(--color-success)',
                        lineHeight: 'var(--leading-tight)'
                      }}>{walletAccount ? formatKsh(walletAccount.total_deposited) : 'KSh 0'}</div>
                      <div className="wallet-label" style={{ 
                        fontSize: 'var(--text-sm)', 
                        color: 'var(--color-text-tertiary)', 
                        marginTop: 'var(--space-2)',
                        textTransform: 'uppercase',
                        letterSpacing: 'var(--tracking-wider)'
                      }}>Total Deposited</div>
                    </div>
                    <div style={{ textAlign: 'center', padding: 'var(--space-6)', background: 'var(--color-warning-light)', borderRadius: 'var(--radius-xl)' }}>
                      <div className="wallet-total-spent numeric-text" style={{ 
                        fontSize: 'var(--text-3xl)', 
                        fontWeight: 'var(--font-weight-semibold)', 
                        color: 'var(--color-warning)',
                        lineHeight: 'var(--leading-tight)'
                      }}>{walletAccount ? formatKsh(walletAccount.total_spent) : 'KSh 0'}</div>
                      <div className="wallet-label" style={{ 
                        fontSize: 'var(--text-sm)', 
                        color: 'var(--color-text-tertiary)', 
                        marginTop: 'var(--space-2)',
                        textTransform: 'uppercase',
                        letterSpacing: 'var(--tracking-wider)'
                      }}>Total Spent</div>
                    </div>
                  </div>
                </TabContent>
              </Tabs>
            </div>

            {activeSection === 'loyalty' && (
              <>
                <Section className="mt-8" style={{ padding: 0 }}>
                  <PageHeader title="Loyalty Statistics" subtitle="Your points overview" kicker="Stats" />
                  <div className="loyalty-stats-grid" style={{ 
                    display: 'grid', 
                    gridTemplateColumns: 'repeat(3, 1fr)', 
                    gap: 'var(--space-4)', 
                    marginBottom: 'var(--space-10)' 
                  }}>
                    <Card className="p-4" style={{ textAlign: 'center' }}>
                      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 'var(--space-3)' }}>
                        <div style={{ 
                          width: '48px', 
                          height: '48px', 
                          borderRadius: 'var(--radius-lg)', 
                          background: 'var(--color-primary-light)', 
                          display: 'flex', 
                          alignItems: 'center', 
                          justifyContent: 'center', 
                          color: 'var(--color-primary)'
                        }}>
                          <TrendingUp size={28} />
                        </div>
                        <div>
                          <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--color-text-tertiary)', textTransform: 'uppercase', letterSpacing: 'var(--tracking-wider)' }}>Total Earned</p>
                          <p className="numeric-text" style={{ margin: 0, fontSize: 'var(--text-2xl)', fontWeight: 'var(--font-weight-semibold)', color: 'var(--color-primary)' }}>{loyaltyAccount?.total_earned?.toLocaleString() || 0}</p>
                        </div>
                      </div>
                    </Card>
                    <Card className="p-4" style={{ textAlign: 'center' }}>
                      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 'var(--space-3)' }}>
                        <div style={{ 
                          width: '48px', 
                          height: '48px', 
                          borderRadius: 'var(--radius-lg)', 
                          background: 'var(--color-warning-light)', 
                          display: 'flex', 
                          alignItems: 'center', 
                          justifyContent: 'center', 
                          color: 'var(--color-warning)'
                        }}>
                          <CreditCard size={28} />
                        </div>
                        <div>
                          <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--color-text-tertiary)', textTransform: 'uppercase', letterSpacing: 'var(--tracking-wider)' }}>Total Redeemed</p>
                          <p style={{ margin: 0, fontSize: 'var(--text-2xl)', fontWeight: 'var(--font-weight-semibold)', color: 'var(--color-warning)' }}>{loyaltyAccount?.total_redeemed?.toLocaleString() || 0}</p>
                        </div>
                      </div>
                    </Card>
                    <Card className="p-4" style={{ textAlign: 'center' }}>
                      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 'var(--space-3)' }}>
                        <div style={{ 
                          width: '48px', 
                          height: '48px', 
                          borderRadius: 'var(--radius-lg)', 
                          background: 'var(--color-accent-light)', 
                          display: 'flex', 
                          alignItems: 'center', 
                          justifyContent: 'center', 
                          color: 'var(--color-text-on-accent)'
                        }}>
                          <DollarSign size={28} />
                        </div>
                        <div>
                          <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--color-text-tertiary)', textTransform: 'uppercase', letterSpacing: 'var(--tracking-wider)' }}>Value Redeemed</p>
                          <p style={{ margin: 0, fontSize: 'var(--text-2xl)', fontWeight: 'var(--font-weight-semibold)', color: 'var(--color-text-on-accent)' }}>{formatKsh((loyaltyAccount?.total_redeemed || 0) * pointValueKes)}</p>
                        </div>
                      </div>
                    </Card>
                  </div>
                </Section>

                <Section className="mt-8" style={{ padding: 0 }}>
                  <PageHeader title="Loyalty Transactions" subtitle="Your points history" kicker="Activity" />
                  {loyaltyLoading ? (
                    <LoadingState message="Loading transactions…" />
                  ) : loyaltyTransactions.length === 0 ? (
                    <EmptyState title="No transactions yet" message="Your points activity will appear here" />
                  ) : (
                    <Table
                      columns={[
                        { key: 'date', header: 'Date', width: '120px', render: (t: LoyaltyTransaction) => new Date(t.created_at).toLocaleDateString() },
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
                              <span className="numeric-text" style={{ color: isPositive ? 'var(--color-success)' : 'var(--color-warning)', fontWeight: 'var(--font-weight-medium)' }}>
                                {isPositive ? '+' : ''}{t.points.toLocaleString()}
                              </span>
                            )
                          }},
                        { key: 'balance', header: 'Balance', width: '100px', render: (t: LoyaltyTransaction) => <span className="numeric-text">{t.balance_after.toLocaleString()}</span> },
                        { key: 'value', header: 'KSh Value', width: '120px', render: (t: LoyaltyTransaction) => {
                            const isPositive = t.points > 0
                            return (
                              <span className="numeric-text" style={{ color: isPositive ? 'var(--color-success)' : 'var(--color-warning)', fontWeight: 'var(--font-weight-medium)' }}>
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
                </Section>

                <Section className="mt-8" style={{ padding: 0 }}>
                  <PageHeader title="How It Works" kicker="Rewards Program" />
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 'var(--space-6)' }}>
                    <Card style={{ padding: 'var(--space-6)', textAlign: 'center' }}>
                      <div style={{ 
                        width: '64px', 
                        height: '64px', 
                        borderRadius: 'var(--radius-lg)', 
                        background: 'var(--color-primary-light)', 
                        display: 'flex', 
                        alignItems: 'center', 
                        justifyContent: 'center', 
                        margin: '0 auto var(--space-4)',
                        color: 'var(--color-primary)'
                      }}>
                        <Gift size={32} />
                      </div>
                      <h3 style={{ margin: '0 0 var(--space-2)', fontSize: 'var(--text-lg)', fontWeight: 'var(--font-weight-semibold)', color: 'var(--color-text-primary)' }}>Earn Points</h3>
                      <p style={{ margin: 0, color: 'var(--color-text-secondary)', lineHeight: 'var(--leading-relaxed)' }}>Earn {pointsPerKes} points for every KSh spent on your orders. Points are awarded on the net amount after discounts.</p>
                    </Card>
                    <Card style={{ padding: 'var(--space-6)', textAlign: 'center' }}>
                      <div style={{ 
                        width: '64px', 
                        height: '64px', 
                        borderRadius: 'var(--radius-lg)', 
                        background: 'var(--color-accent-light)', 
                        display: 'flex', 
                        alignItems: 'center', 
                        justifyContent: 'center', 
                        margin: '0 auto var(--space-4)',
                        color: 'var(--color-text-on-accent)'
                      }}>
                        <Shield size={32} />
                      </div>
                      <h3 style={{ margin: '0 0 var(--space-2)', fontSize: 'var(--text-lg)', fontWeight: 'var(--font-weight-semibold)', color: 'var(--color-text-primary)' }}>Points Value</h3>
                      <p style={{ margin: 0, color: 'var(--color-text-secondary)', lineHeight: 'var(--leading-relaxed)' }}>Each point is worth {formatKsh(pointValueKes)}. Points are applied as a discount on future orders.</p>
                    </Card>
                    <Card style={{ padding: 'var(--space-6)', textAlign: 'center' }}>
                      <div style={{ 
                        width: '64px', 
                        height: '64px', 
                        borderRadius: 'var(--radius-lg)', 
                        background: 'var(--color-warning-light)', 
                        display: 'flex', 
                        alignItems: 'center', 
                        justifyContent: 'center', 
                        margin: '0 auto var(--space-4)',
                        color: 'var(--color-warning)'
                      }}>
                        <CreditCard size={32} />
                      </div>
                      <h3 style={{ margin: '0 0 var(--space-2)', fontSize: 'var(--text-lg)', fontWeight: 'var(--font-weight-semibold)', color: 'var(--color-text-primary)' }}>Redeem Anytime</h3>
                      <p style={{ margin: 0, color: 'var(--color-text-secondary)', lineHeight: 'var(--leading-relaxed)' }}>Use your points to discount future orders at checkout. Minimum redemption is {minimumRedemption.toLocaleString()} points.</p>
                    </Card>
                  </div>
                </Section>
              </>
            )}

            {activeSection === 'recharge' && (
              <>
                <Section className="mt-8" style={{ padding: 0 }}>
                  <PageHeader title="Wallet Transactions" subtitle="Complete transaction history" kicker="Activity" />
                  {walletLoading ? (
                    <LoadingState message="Loading transactions…" />
                  ) : walletTransactions.length === 0 ? (
                    <EmptyState title="No transactions yet" message="Your wallet activity will appear here" />
                  ) : (
                    <Table
                      columns={[
                        { key: 'date', header: 'Date', width: '120px', render: (t: WalletTransaction) => new Date(t.created_at).toLocaleDateString() },
                        { key: 'type', header: 'Type', width: '160px', render: (t: WalletTransaction) => {
                            const typeLabels: Record<string, string> = {
                              'recharge_approved': 'Recharge Approved',
                              'recharge_pending': 'Recharge Pending',
                              'recharge_rejected': 'Recharge Rejected',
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
                              <span className="numeric-text" style={{ color: isPositive ? 'var(--color-success)' : 'var(--color-warning)', fontWeight: 'var(--font-weight-medium)' }}>
                                {isPositive ? '+' : ''}{formatKsh(Math.abs(t.amount))}
                              </span>
                            )
                          }},
                        { key: 'balance', header: 'Balance', width: '120px', render: (t: WalletTransaction) => <span className="numeric-text">{formatKsh(t.balance_after)}</span> },
                        { key: 'description', header: 'Description', render: (t: WalletTransaction) => t.description || '—' },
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
                </Section>

                <Section className="mt-8" style={{ padding: 0 }}>
                  <PageHeader title="Recharge Requests" subtitle="Pending and approved recharges" kicker="Recharges" actions={
                    <Button variant="primary" onClick={() => setShowRechargeModal(true)}>
                      <PlusCircle size={18} /> Request Recharge
                    </Button>
                  } />
                  {rechargeLoading ? (
                    <LoadingState message="Loading recharges…" />
                  ) : rechargeHistory.length === 0 ? (
                    <EmptyState title="No recharge requests" message="Your recharge history will appear here" action={{ label: 'Request Recharge', onClick: () => setShowRechargeModal(true) }} />
                  ) : (
                    <Table
                      columns={[
                        { key: 'date', header: 'Date', width: '120px', render: (r: RechargeRequest) => new Date(r.created_at).toLocaleDateString() },
                        { key: 'amount', header: 'Amount', width: '120px', render: (r: RechargeRequest) => <span className="numeric-text">{formatKsh(r.amount)}</span> },
                        { key: 'reference', header: 'Reference', width: '180px', render: (r: RechargeRequest) => r.payment_reference },
                        { key: 'method', header: 'Method', width: '120px', render: (r: RechargeRequest) => r.payment_method },
                        { key: 'status', header: 'Status', width: '140px', render: (r: RechargeRequest) => (
                          <Badge variant={
                            r.status === 'approved' ? 'success' :
                            r.status === 'rejected' ? 'error' :
                            'warning'
                          }>{r.status.charAt(0).toUpperCase() + r.status.slice(1)}</Badge>
                        )},
                        { key: 'note', header: 'Admin Note', render: (r: RechargeRequest) => r.admin_note || '—' },
                      ]}
                      data={rechargeHistory}
                      keyField="id"
                      loading={rechargeLoading}
                      emptyMessage="No recharge requests found"
                      striped
                      hoverable
                    />
                  )}
                  {rechargeHistory.length >= 20 && (
                    <div className="flex justify-center gap-2 mt-6">
                      <Button variant="secondary" size="sm" disabled={rechargePage === 1} onClick={() => setRechargePage(p => p - 1)}><ChevronLeft size={18} /></Button>
                      <span className="flex items-center text-tertiary">Page {rechargePage}</span>
                      <Button variant="secondary" size="sm" onClick={() => setRechargePage(p => p + 1)}><ChevronRight size={18} /></Button>
                    </div>
                  )}
                </Section>

                <Section className="mt-8" style={{ padding: 0 }}>
                  <PageHeader title="How Recharge Works" kicker="Wallet" />
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 'var(--space-6)' }}>
                    <Card style={{ padding: 'var(--space-6)', textAlign: 'center' }}>
                      <div style={{ 
                        width: '64px', 
                        height: '64px', 
                        borderRadius: 'var(--radius-lg)', 
                        background: 'var(--color-primary-light)', 
                        display: 'flex', 
                        alignItems: 'center', 
                        justifyContent: 'center', 
                        margin: '0 auto var(--space-4)',
                        color: 'var(--color-primary)'
                      }}>
                        <PlusCircle size={32} />
                      </div>
                      <h3 style={{ margin: '0 0 var(--space-2)', fontSize: 'var(--text-lg)', fontWeight: 'var(--font-weight-semibold)', color: 'var(--color-text-primary)' }}>Add Funds</h3>
                      <p style={{ margin: 0, color: 'var(--color-text-secondary)', lineHeight: 'var(--leading-relaxed)' }}>Deposit money into your wallet via M-Pesa. Funds are added after admin verification.</p>
                    </Card>
                    <Card style={{ padding: 'var(--space-6)', textAlign: 'center' }}>
                      <div style={{ 
                        width: '64px', 
                        height: '64px', 
                        borderRadius: 'var(--radius-lg)', 
                        background: 'var(--color-accent-light)', 
                        display: 'flex', 
                        alignItems: 'center', 
                        justifyContent: 'center', 
                        margin: '0 auto var(--space-4)',
                        color: 'var(--color-text-on-accent)'
                      }}>
                        <Shield size={32} />
                      </div>
                      <h3 style={{ margin: '0 0 var(--space-2)', fontSize: 'var(--text-lg)', fontWeight: 'var(--font-weight-semibold)', color: 'var(--color-text-primary)' }}>Secure Payments</h3>
                      <p style={{ margin: 0, color: 'var(--color-text-secondary)', lineHeight: 'var(--leading-relaxed)' }}>Pay with wallet balance at checkout. No need to enter payment details every time.</p>
                    </Card>
                    <Card style={{ padding: 'var(--space-6)', textAlign: 'center' }}>
                      <div style={{ 
                        width: '64px', 
                        height: '64px', 
                        borderRadius: 'var(--radius-lg)', 
                        background: 'var(--color-success-light)', 
                        display: 'flex', 
                        alignItems: 'center', 
                        justifyContent: 'center', 
                        margin: '0 auto var(--space-4)',
                        color: 'var(--color-success)'
                      }}>
                        <Gift size={32} />
                      </div>
                      <h3 style={{ margin: '0 0 var(--space-2)', fontSize: 'var(--text-lg)', fontWeight: 'var(--font-weight-semibold)', color: 'var(--color-text-primary)' }}>Earn Loyalty Points</h3>
                      <p style={{ margin: 0, color: 'var(--color-text-secondary)', lineHeight: 'var(--leading-relaxed)' }}>Wallet purchases earn loyalty points at the same rate: 1 point per KSh 100 spent.</p>
                    </Card>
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
        onClose={() => { setShowPinModal(false); setPinForm({ fullName: '', phone: '', pin: '', confirmPin: '' }); setError(''); }}
        title={pinMode === 'register' ? 'Join Pazuri Rewards' : 'Loyalty Login'}
        size="md"
      >
        <div className="loyalty-pin-modal" style={{ padding: 'var(--space-4) 0' }}>
          <div className="loyalty-pin-tabs" style={{ display: 'flex', borderBottom: '1px solid var(--color-border-light)', marginBottom: 'var(--space-6)' }}>
            <button
              type="button"
              style={{ 
                padding: 'var(--space-3) var(--space-6)', 
                border: 'none', 
                background: 'transparent', 
                color: pinMode === 'login' ? 'var(--color-primary)' : 'var(--color-text-tertiary)',
                fontWeight: 'var(--font-weight-medium)',
                fontSize: 'var(--text-base)',
                borderBottom: pinMode === 'login' ? '2px solid var(--color-primary)' : '2px solid transparent',
                marginBottom: '-1px',
                cursor: 'pointer'
              }}
              onClick={() => { setPinMode('login'); setError(''); setPinForm({ fullName: '', phone: '', pin: '', confirmPin: '' }); }}
            >
              Login
            </button>
            <button
              type="button"
              style={{ 
                padding: 'var(--space-3) var(--space-6)', 
                border: 'none', 
                background: 'transparent', 
                color: pinMode === 'register' ? 'var(--color-primary)' : 'var(--color-text-tertiary)',
                fontWeight: 'var(--font-weight-medium)',
                fontSize: 'var(--text-base)',
                borderBottom: pinMode === 'register' ? '2px solid var(--color-primary)' : '2px solid transparent',
                marginBottom: '-1px',
                cursor: 'pointer'
              }}
              onClick={() => { setPinMode('register'); setError(''); setPinForm({ fullName: '', phone: '', pin: '', confirmPin: '' }); }}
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
            <form onSubmit={(e) => { e.preventDefault(); handleLogin(e); }} className="loyalty-pin-form" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
              <div className="form-group">
                <label className="form-label">Phone Number</label>
                <div className="relative">
                  <span className="phone-prefix" style={{ position: 'absolute', left: 'var(--space-4)', color: 'var(--color-text-tertiary)', fontWeight: 'var(--font-weight-medium)', zIndex: 1 }}>🇰🇪 +254</span>
                  <Input
                    type="tel"
                    name="phone"
                    placeholder="7XX XXX XXX"
                    value={pinForm.phone}
                    onChange={handlePinInput}
                    required
                    inputMode="numeric"
                    autoComplete="tel"
                    style={{ paddingLeft: '88px' }}
                  />
                </div>
              </div>
              <div className="form-group">
                <label className="form-label">4-Digit PIN</label>
                <div className="relative">
                  <Input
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
                    className="pin-toggle"
                    onClick={() => setShowPin(!showPin)}
                    aria-label={showPin ? 'Hide PIN' : 'Show PIN'}
                    style={{ position: 'absolute', right: 'var(--space-3)', top: '50%', transform: 'translateY(-50%)', background: 'none', border: 'none', color: 'var(--color-text-tertiary)' }}
                  >
                    {showPin ? <Eye size={20} /> : <EyeOff size={20} />}
                  </button>
                </div>
              </div>
              <Button type="submit" className="w-full mt-4" size="lg" loading={loading}>
                <Gift size={20} /> Login
              </Button>
            </form>
          )}

          {pinMode === 'register' && (
            <form onSubmit={(e) => { e.preventDefault(); handleRegister(e); }} className="loyalty-pin-form" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
              <div className="form-group">
                <label className="form-label">Full Name</label>
                <Input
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
                <label className="form-label">Phone Number</label>
                <div className="relative">
                  <span className="phone-prefix" style={{ position: 'absolute', left: 'var(--space-4)', color: 'var(--color-text-tertiary)', fontWeight: 'var(--font-weight-medium)', zIndex: 1 }}>🇰🇪 +254</span>
                  <Input
                    type="tel"
                    name="phone"
                    placeholder="7XX XXX XXX"
                    value={pinForm.phone}
                    onChange={handlePinInput}
                    required
                    inputMode="numeric"
                    autoComplete="tel"
                    style={{ paddingLeft: '88px' }}
                  />
                </div>
              </div>
              <div className="form-group">
                <label className="form-label">Create 4-Digit PIN</label>
                <div className="relative">
                  <Input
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
                    className="pin-toggle"
                    onClick={() => setShowPin(!showPin)}
                    aria-label={showPin ? 'Hide PIN' : 'Show PIN'}
                    style={{ position: 'absolute', right: 'var(--space-3)', top: '50%', transform: 'translateY(-50%)', background: 'none', border: 'none', color: 'var(--color-text-tertiary)' }}
                  >
                    {showPin ? <Eye size={20} /> : <EyeOff size={20} />}
                  </button>
                </div>
              </div>
              <div className="form-group">
                <label className="form-label">Confirm PIN</label>
                <div className="relative">
                  <Input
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
              <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--color-text-tertiary)', textAlign: 'center' }}>
                By registering, you agree to our <a href="/terms" style={{ color: 'var(--color-primary)', textDecoration: 'underline' }}>Terms & Conditions</a> and <a href="/privacy" style={{ color: 'var(--color-primary)', textDecoration: 'underline' }}>Privacy Policy</a>.
              </p>
              <Button type="submit" className="w-full mt-4" size="lg" loading={loading}>
                <Plus size={20} /> Create Account
              </Button>
            </form>
          )}
        </div>
      </Modal>

      {/* Recharge Modal */}
      <Modal
        isOpen={showRechargeModal}
        onClose={() => { setShowRechargeModal(false); setRechargeForm({ amount: '', payment_reference: '', payment_method: 'M-Pesa' }); setError(''); }}
        title="Request Wallet Recharge"
        size="md"
      >
        <form onSubmit={handleRechargeSubmit} className="recharge-form" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
          <div className="form-group">
            <label className="form-label">Recharge Amount (KES)</label>
            <Input
              type="number"
              name="amount"
              placeholder="Enter amount (e.g., 1000)"
              value={rechargeForm.amount}
              onChange={(e) => setRechargeForm(prev => ({ ...prev, amount: e.target.value }))}
              required
              inputMode="numeric"
              min="1"
              step="1"
            />
            <p className="form-hint">Minimum recharge: KSh 100</p>
          </div>
          <div className="form-group">
            <label className="form-label">Payment Reference</label>
            <Input
              type="text"
              name="payment_reference"
              placeholder="M-Pesa transaction code (e.g., QKX1234ABC)"
              value={rechargeForm.payment_reference}
              onChange={(e) => setRechargeForm(prev => ({ ...prev, payment_reference: e.target.value }))}
              required
              autoComplete="off"
            />
            <p className="form-hint">Enter the M-Pesa transaction confirmation code</p>
          </div>
          <div className="form-group">
            <label className="form-label">Payment Method</label>
            <select
              name="payment_method"
              value={rechargeForm.payment_method}
              onChange={(e) => setRechargeForm(prev => ({ ...prev, payment_method: e.target.value }))}
              className="form-select form-input-md"
            >
              <option value="M-Pesa">M-Pesa</option>
              <option value="Bank Transfer">Bank Transfer</option>
              <option value="Cash">Cash Deposit</option>
            </select>
          </div>
          <div style={{ padding: 'var(--space-4)', background: 'var(--color-primary-light)', borderRadius: 'var(--radius-lg)', border: '1px solid var(--color-primary-light)' }}>
            <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--color-primary)' }}>
              <strong>Note:</strong> Recharge requests are reviewed by our team. Funds will be added to your wallet once approved. You'll receive a notification when the recharge is processed.
            </p>
          </div>
          <Button type="submit" className="w-full mt-4" size="lg" loading={loading}>
            <PlusCircle size={20} /> Submit Recharge Request
          </Button>
        </form>
      </Modal>
    </div>
  )
}