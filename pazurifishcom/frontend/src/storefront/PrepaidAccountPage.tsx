import React, { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { getLegalSessionId } from '../lib/legal-session'
import {
  Wallet,
  ArrowLeft,
  Eye,
  Plus,
  Minus,
  LogOut,
  Menu,
  X,
  Shield,
  TrendingUp,
  CreditCard,
  History,
  RefreshCw,
  Bell,
  AlertCircle,
  CheckCircle,
  PlusCircle,
  MinusCircle,
  ShoppingBag,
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
  Smartphone,
  User,
  Building2,
  Receipt,
  ArrowRight,
  Lock,
  Unlock,
} from 'lucide-react'
import { apiUrl, customerApi, walletApi, formatKsh, formatKenyanPhone, type WalletAccount, type WalletTransaction, type RechargeRequest, type Order } from './shared'
import { formatKenyanPhone as formatPhone, toKenyanNationalInput } from '../lib/phone'
import { Button, Input, Badge, Modal, LoadingState, EmptyState, PageHeader, Card, Section, Table, Tabs, TabList, TabTrigger, TabContent } from '../components/SharedComponents'
import PazuriBrand from '../components/PazuriBrand/PazuriBrand.jsx'
import './PrepaidAccountPage.css'

export default function PrepaidAccountPage() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [walletToken, setWalletToken] = useState<string | null>(() => localStorage.getItem('pazuri-wallet-token'))
  const [customer, setCustomer] = useState<any>(null)
  const [walletAccount, setWalletAccount] = useState<WalletAccount | null>(null)
  const [walletTransactions, setWalletTransactions] = useState<WalletTransaction[]>([])
  const [rechargeHistory, setRechargeHistory] = useState<RechargeRequest[]>([])
  const [customerOrders, setCustomerOrders] = useState<Order[]>([])
  const [ordersError, setOrdersError] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [showPinModal, setShowPinModal] = useState(false)
  const [pinMode, setPinMode] = useState<'register' | 'login'>('login')
  const [pinForm, setPinForm] = useState({
    fullName: '',
    email: '',
    phone: '',
    pin: '',
    confirmPin: '',
  })
  const [showPin, setShowPin] = useState(false)
  const [activeTab, setActiveTab] = useState<'wallet' | 'transactions' | 'topups' | 'orders'>('wallet')
  const [walletPage, setWalletPage] = useState(1)
  const [walletLoading, setWalletLoading] = useState(false)
  const [transactionsPage, setTransactionsPage] = useState(1)
  const [transactionsLoading, setTransactionsLoading] = useState(false)
  const [rechargePage, setRechargePage] = useState(1)
  const [rechargeLoading, setRechargeLoading] = useState(false)
  const [ordersPage, setOrdersPage] = useState(1)
  const [ordersLoading, setOrdersLoading] = useState(false)
  const [showRechargeModal, setShowRechargeModal] = useState(false)
  const [rechargeForm, setRechargeForm] = useState({
    amount: '',
    paymentMethod: 'M-Pesa',
  })
  const [rechargeSubmitting, setRechargeSubmitting] = useState(false)
  const [rechargeError, setRechargeError] = useState('')

  const clearWalletSession = () => {
    localStorage.removeItem('pazuri-wallet-token')
    setWalletToken(null)
    setCustomer(null)
    setWalletAccount(null)
    setWalletTransactions([])
    setRechargeHistory([])
    setCustomerOrders([])
  }

  const loadWalletData = async () => {
    if (!walletToken) return
    setWalletLoading(true)
    setError('')
    try {
      const [walletRes, transactionsRes, rechargesRes, customerRes] = await Promise.all([
        fetch(apiUrl('wallet/balance'), { headers: { Authorization: `Bearer ${walletToken}` } }),
        fetch(apiUrl('wallet/transactions?page=1&per_page=20'), { headers: { Authorization: `Bearer ${walletToken}` } }),
        fetch(apiUrl('wallet/recharge/history?page=1&per_page=20'), { headers: { Authorization: `Bearer ${walletToken}` } }),
        fetch(apiUrl('customers/me'), { headers: { Authorization: `Bearer ${walletToken}` } }),
      ])
      if (!walletRes.ok) throw new Error('Failed to load wallet')
      if (!transactionsRes.ok) throw new Error('Failed to load transactions')
      if (!rechargesRes.ok) throw new Error('Failed to load recharge history')
      if (!customerRes.ok) throw new Error('Failed to load customer info')

      const walletData = await walletRes.json()
      const transactionsData = await transactionsRes.json()
      const rechargesData = await rechargesRes.json()
      const customerData = await customerRes.json()

      setWalletAccount(walletData.wallet)
      setWalletTransactions(transactionsData.transactions || [])
      setRechargeHistory(rechargesData.recharges || [])
      setCustomer(customerData.customer)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load wallet data')
    } finally {
      setWalletLoading(false)
    }
  }

  const loadCustomerOrders = async () => {
    if (!walletToken) return
    setOrdersLoading(true)
    setOrdersError('')
    try {
      const response = await fetch(apiUrl('customers/me/orders?page=1&per_page=10'), {
        headers: { Authorization: `Bearer ${walletToken}` },
      })
      if (!response.ok) throw new Error('Failed to load orders')
      const data = await response.json()
      setCustomerOrders(data.orders || [])
    } catch (err) {
      setOrdersError(err instanceof Error ? err.message : 'Failed to load orders')
    } finally {
      setOrdersLoading(false)
    }
  }

  useEffect(() => {
    if (walletToken) {
      loadWalletData()
      loadCustomerOrders()
    }
  }, [walletToken])

  const handleLogin = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!pinForm.phone || !pinForm.pin) {
      setError('Phone and PIN are required')
      return
    }
    setLoading(true)
    setError('')
    try {
      const response = await fetch(apiUrl('wallet/login'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ phone: pinForm.phone, pin: pinForm.pin }),
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Login failed')
      localStorage.setItem('pazuri-wallet-token', data.token)
      setWalletToken(data.token)
      setPinForm({ fullName: '', email: '', phone: '', pin: '', confirmPin: '' })
      setShowPinModal(false)
      await loadWalletData()
      await loadCustomerOrders()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  const handleRegister = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!pinForm.fullName || !pinForm.email || !pinForm.phone || !pinForm.pin || !pinForm.confirmPin) {
      setError('All fields are required')
      return
    }
    if (pinForm.pin !== pinForm.confirmPin) {
      setError('PINs do not match')
      return
    }
    if (pinForm.pin.length !== 4 || !/^\d{4}$/.test(pinForm.pin)) {
      setError('PIN must be 4 digits')
      return
    }
    setLoading(true)
    setError('')
    try {
      const response = await fetch(apiUrl('wallet/register'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          full_name: pinForm.fullName,
          email: pinForm.email,
          phone: pinForm.phone,
          pin: pinForm.pin,
          pin_confirmation: pinForm.confirmPin,
        }),
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Registration failed')
      localStorage.setItem('pazuri-wallet-token', data.token)
      setWalletToken(data.token)
      setPinForm({ fullName: '', email: '', phone: '', pin: '', confirmPin: '' })
      setShowPinModal(false)
      await loadWalletData()
      await loadCustomerOrders()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed')
    } finally {
      setLoading(false)
    }
  }

  const handleLogout = () => {
    clearWalletSession()
    navigate('/')
  }

  const handleTopUp = async () => {
    const amount = parseFloat(rechargeForm.amount)
    if (!amount || amount < 10) {
      setRechargeError('Minimum top-up amount is KES 10')
      return
    }
    if (!walletToken) return

    setRechargeSubmitting(true)
    setRechargeError('')
    try {
      // First, create a recharge request
      const rechargeResponse = await fetch(apiUrl('wallet/recharge/request'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${walletToken}` },
        body: JSON.stringify({ amount, payment_method: rechargeForm.paymentMethod }),
      })
      const rechargeData = await rechargeResponse.json()
      if (!rechargeResponse.ok) throw new Error(rechargeData.error || 'Failed to create recharge request')

      setRechargeForm({ amount: '', paymentMethod: 'M-Pesa' })
      setRechargeError('')
      // Refresh data after a short delay to allow for callback processing
      setTimeout(() => {
        loadWalletData()
        loadCustomerOrders()
      }, 3000)
    } catch (err) {
      setRechargeError(err instanceof Error ? err.message : 'Top-up failed')
    } finally {
      setRechargeSubmitting(false)
    }
  }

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

  const getTransactionTypeLabel = (type: string) => {
    const labels: Record<string, string> = {
      topup: 'Top-up',
      purchase: 'Purchase',
      refund: 'Refund',
      reversal: 'Reversal',
      adjustment: 'Adjustment',
    }
    return labels[type] || type
  }

  const getTransactionTypeColor = (type: string) => {
    const colors: Record<string, string> = {
      topup: 'green',
      purchase: 'blue',
      refund: 'orange',
      reversal: 'red',
      adjustment: 'gray',
    }
    return colors[type] || 'gray'
  }

  const getStatusBadge = (status: string) => {
    const config: Record<string, { label: string; variant: 'success' | 'warning' | 'error' | 'default' }> = {
      completed: { label: 'Completed', variant: 'success' },
      pending: { label: 'Pending', variant: 'warning' },
      failed: { label: 'Failed', variant: 'error' },
      cancelled: { label: 'Cancelled', variant: 'default' },
    }
    return config[status] || { label: status, variant: 'default' }
  }

  if (!walletToken) {
    return (
      <div className="prepaid-page">
        <div className="prepaid-welcome">
          <div className="prepaid-welcome-card">
            <div className="prepaid-welcome-brand">
              <PazuriBrand className="prepaid-welcome-logo" />
              <h1>Prepaid Account</h1>
              <p className="prepaid-welcome-tagline">Manage your Pazuri Fish prepaid wallet. Top up, track transactions, and pay for orders seamlessly.</p>
            </div>
            <div className="prepaid-tabs" role="tablist">
              <button role="tab" aria-selected={pinMode === 'login'} className={pinMode === 'login' ? 'active' : ''} onClick={() => setPinMode('login')}>Sign In</button>
              <button role="tab" aria-selected={pinMode === 'register'} className={pinMode === 'register' ? 'active' : ''} onClick={() => setPinMode('register')}>Create Account</button>
            </div>
            {pinMode === 'login' ? (
              <form onSubmit={handleLogin} className="prepaid-phone-form">
                <label htmlFor="wallet-phone" className="form-label">Registered phone number</label>
                <div className="phone-input-wrapper">
                  <span className="phone-prefix">🇰🇪 +254</span>
                  <input
                    id="wallet-phone"
                    type="tel"
                    inputMode="numeric"
                    autoComplete="tel-national"
                    placeholder="Enter your mobile number"
                    value={pinForm.phone}
                    onChange={(e) => setPinForm({ ...pinForm, phone: toKenyanNationalInput(e.target.value) })}
                    required
                    disabled={loading}
                  />
                </div>
                <label htmlFor="wallet-pin" className="form-label">4-digit PIN</label>
                <div className="pin-input-wrapper">
                  <input
                    id="wallet-pin"
                    type={showPin ? 'tel' : 'password'}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    placeholder="PIN"
                    value={pinForm.pin}
                    onChange={(e) => setPinForm({ ...pinForm, pin: e.target.value })}
                    required
                    maxLength={4}
                    disabled={loading}
                  />
                  <button type="button" className="pin-toggle" onClick={() => setShowPin(!showPin)} aria-label={showPin ? 'Hide PIN' : 'Show PIN'}>
                    {showPin ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
                {error && <p className="form-error" role="alert">{error}</p>}
                <button type="submit" className="primary-button" disabled={loading}>
                  {loading ? <Loader2 size={18} className="animate-spin" /> : 'Sign In'}
                </button>
                <p className="prepaid-welcome-note">
                  Don't have an account? <button type="button" className="btn-link" onClick={() => setPinMode('register')}>Create one</button>
                </p>
              </form>
            ) : (
              <form onSubmit={handleRegister} className="prepaid-phone-form">
                <label htmlFor="reg-fullname" className="form-label">Full Name</label>
                <input id="reg-fullname" type="text" autoComplete="name" placeholder="Enter your full name" value={pinForm.fullName} onChange={(e) => setPinForm({ ...pinForm, fullName: e.target.value })} required disabled={loading} />
                <label htmlFor="reg-email" className="form-label">Email Address</label>
                <input id="reg-email" type="email" autoComplete="email" placeholder="Enter your email" value={pinForm.email} onChange={(e) => setPinForm({ ...pinForm, email: e.target.value })} required disabled={loading} />
                <label htmlFor="reg-phone" className="form-label">Mobile Number</label>
                <div className="phone-input-wrapper">
                  <span className="phone-prefix">🇰🇪 +254</span>
                  <input
                    id="reg-phone"
                    type="tel"
                    inputMode="numeric"
                    autoComplete="tel-national"
                    placeholder="Enter your mobile number"
                    value={pinForm.phone}
                    onChange={(e) => setPinForm({ ...pinForm, phone: toKenyanNationalInput(e.target.value) })}
                    required
                    disabled={loading}
                  />
                </div>
                <label htmlFor="reg-pin" className="form-label">Create 4-digit PIN</label>
                <input
                  id="reg-pin"
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  placeholder="PIN"
                  value={pinForm.pin}
                  onChange={(e) => setPinForm({ ...pinForm, pin: e.target.value })}
                  required
                  maxLength={4}
                  minLength={4}
                  disabled={loading}
                />
                <label htmlFor="reg-confirm-pin" className="form-label">Confirm PIN</label>
                <input
                  id="reg-confirm-pin"
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  placeholder="Confirm PIN"
                  value={pinForm.confirmPin}
                  onChange={(e) => setPinForm({ ...pinForm, confirmPin: e.target.value })}
                  required
                  maxLength={4}
                  minLength={4}
                  disabled={loading}
                />
                <label className="form-label checkbox-label">
                  <input type="checkbox" checked={false} onChange={() => {}} required />
                  <span>I agree to the <a href="/terms" target="_blank" rel="noopener noreferrer">Terms &amp; Conditions</a> and <a href="/privacy" target="_blank" rel="noopener noreferrer">Privacy Policy</a></span>
                </label>
                {error && <p className="form-error" role="alert">{error}</p>}
                <button type="submit" className="primary-button" disabled={loading}>
                  {loading ? <Loader2 size={18} className="animate-spin" /> : 'Create Account'}
                </button>
                <p className="prepaid-welcome-note">
                  Already have an account? <button type="button" className="btn-link" onClick={() => setPinMode('login')}>Sign In</button>
                </p>
               </form>
             )}
           </div>
         </div>
       </div>
       )
  }

  return (
    <div className="prepaid-page">
      <header className="prepaid-header">
        <div className="prepaid-header-inner">
          <div className="prepaid-header-brand">
            <PazuriBrand className="prepaid-header-logo" />
            <div>
              <h1>Prepaid Account</h1>
              <p className="prepaid-header-subtitle">{customer?.full_name || 'Customer'}</p>
            </div>
          </div>
          <div className="prepaid-header-actions">
            <button className="btn btn-ghost" onClick={handleLogout}>
              <LogOut size={18} />
              Sign Out
            </button>
          </div>
        </div>
      </header>

      <main className="prepaid-main">
        {/* Wallet Balance Card */}
        <section className="prepaid-section">
          <Card className="prepaid-balance-card">
            <div className="prepaid-balance-header">
              <div>
                <h2>PREPAID ACCOUNT BALANCE</h2>
                <p className="prepaid-balance-subtitle">Available for orders</p>
              </div>
              <div className="prepaid-balance-amount">
                {walletLoading ? (
                  <LoadingState size="lg" />
                ) : (
                  formatKsh(walletAccount?.balance || 0)
                )}
              </div>
            </div>
            <div className="prepaid-balance-actions">
              <Button
                variant="primary"
                size="lg"
                icon={<PlusCircle size={18} />}
                onClick={() => setShowRechargeModal(true)}
                disabled={walletLoading}
              >
                TOP UP ACCOUNT
              </Button>
            </div>
            <div className="prepaid-balance-stats">
              <div className="prepaid-stat">
                <span className="prepaid-stat-label">Total Deposited</span>
                <strong className="prepaid-stat-value">{formatKsh(walletAccount?.total_deposited || 0)}</strong>
              </div>
              <div className="prepaid-stat">
                <span className="prepaid-stat-label">Total Spent</span>
                <strong className="prepaid-stat-value">{formatKsh(walletAccount?.total_spent || 0)}</strong>
              </div>
              <div className="prepaid-stat">
                <span className="prepaid-stat-label">Transactions</span>
                <strong className="prepaid-stat-value">{walletTransactions?.length || 0}</strong>
              </div>
            </div>
          </Card>
        </section>

        {/* Customer Info */}
        <section className="prepaid-section">
          <Card className="prepaid-info-card">
            <h3 className="prepaid-section-title">
              <User size={20} /> Account Information
            </h3>
            <div className="prepaid-info-grid">
              <div className="prepaid-info-item">
                <span className="prepaid-info-label">Name</span>
                <strong>{customer?.full_name || '—'}</strong>
              </div>
              <div className="prepaid-info-item">
                <span className="prepaid-info-label">Mobile</span>
                <strong>{customer?.phone ? formatPhone(customer.phone) : '—'}</strong>
              </div>
              <div className="prepaid-info-item">
                <span className="prepaid-info-label">Email</span>
                <strong>{customer?.email || '—'}</strong>
              </div>
              <div className="prepaid-info-item">
                <span className="prepaid-info-label">Member Since</span>
                <strong>{walletAccount?.created_at ? new Date(walletAccount.created_at).toLocaleDateString() : '—'}</strong>
              </div>
            </div>
          </Card>
        </section>

        {/* Tabbed Content */}
        <section className="prepaid-section">
          <Tabs defaultValue={activeTab} onValueChange={setActiveTab} className="prepaid-tabs-container">
            <TabList className="prepaid-tab-list">
              <TabTrigger value="wallet" className="prepaid-tab-trigger">
                <Wallet size={16} /> Wallet
              </TabTrigger>
              <TabTrigger value="transactions" className="prepaid-tab-trigger">
                <History size={16} /> Transactions
              </TabTrigger>
              <TabTrigger value="topups" className="prepaid-tab-trigger">
                <PlusCircle size={16} /> Top-ups
              </TabTrigger>
              <TabTrigger value="orders" className="prepaid-tab-trigger">
                <ShoppingBag size={16} /> Orders
              </TabTrigger>
            </TabList>

            <TabContent value="wallet" className="prepaid-tab-content">
              <div className="prepaid-empty-state">
                <div className="prepaid-empty-icon">
                  <CreditCard size={48} />
                </div>
                <h3>Your Prepaid Wallet</h3>
                <p>Use your prepaid balance to pay for orders instantly. Top up your account using M-Pesa.</p>
                <Button variant="primary" icon={<PlusCircle size={18} />} onClick={() => setShowRechargeModal(true)}>
                  TOP UP NOW
                </Button>
              </div>
            </TabContent>

            <TabContent value="transactions" className="prepaid-tab-content">
              {walletTransactions.length === 0 ? (
                <div className="prepaid-empty-state">
                  <div className="prepaid-empty-icon">
                    <History size={48} />
                  </div>
                  <h3>No Transactions Yet</h3>
                  <p>Your wallet transactions will appear here after you make purchases or top up.</p>
                </div>
              ) : (
                <div className="prepaid-table-container">
                  <Table>
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Type</th>
                        <th>Description</th>
                        <th className="numeric">Amount</th>
                        <th className="numeric">Balance</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {walletTransactions.map((tx) => (
                        <tr key={tx.id}>
                          <td>{new Date(tx.created_at).toLocaleDateString()}</td>
                          <td>
                            <Badge variant={getTransactionTypeColor(tx.transaction_type) as any}>
                              {getTransactionTypeLabel(tx.transaction_type)}
                            </Badge>
                          </td>
                          <td>{tx.description || '—'}</td>
                          <td className="numeric">
                            {tx.transaction_type === 'topup' || tx.transaction_type === 'refund' ? '+' : '-'}{formatKsh(tx.amount)}
                          </td>
                          <td className="numeric">{formatKsh(tx.balance_after)}</td>
                          <td>
                            <Badge variant="success">Completed</Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                </div>
              )}
            </TabContent>

            <TabContent value="topups" className="prepaid-tab-content">
              {rechargeHistory.length === 0 ? (
                <div className="prepaid-empty-state">
                  <div className="prepaid-empty-icon">
                    <PlusCircle size={48} />
                  </div>
                  <h3>No Top-ups Yet</h3>
                  <p>Your M-Pesa top-up history will appear here.</p>
                  <Button variant="primary" icon={<PlusCircle size={18} />} onClick={() => setShowRechargeModal(true)}>
                    TOP UP NOW
                  </Button>
                </div>
              ) : (
                <div className="prepaid-table-container">
                  <Table>
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Amount</th>
                        <th>Method</th>
                        <th>Reference</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rechargeHistory.map((recharge) => (
                        <tr key={recharge.id}>
                          <td>{new Date(recharge.created_at).toLocaleDateString()}</td>
                          <td>{formatKsh(recharge.amount)}</td>
                          <td>{recharge.payment_method}</td>
                          <td>{recharge.payment_reference || '—'}</td>
                          <td>
                            <Badge variant={getStatusBadge(recharge.status).variant as any}>
                              {getStatusBadge(recharge.status).label}
                            </Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                </div>
              )}
            </TabContent>

            <TabContent value="orders" className="prepaid-tab-content">
              {ordersLoading ? (
                <LoadingState />
              ) : ordersError ? (
                <div className="prepaid-empty-state">
                  <AlertCircle size={48} />
                  <h3>Error Loading Orders</h3>
                  <p>{ordersError}</p>
                </div>
              ) : customerOrders.length === 0 ? (
                <div className="prepaid-empty-state">
                  <div className="prepaid-empty-icon">
                    <ShoppingBag size={48} />
                  </div>
                  <h3>No Orders Yet</h3>
                  <p>Your order history will appear here.</p>
                </div>
              ) : (
                <div className="prepaid-table-container">
                  <Table>
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Order #</th>
                        <th>Items</th>
                        <th className="numeric">Total</th>
                        <th>Payment</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {customerOrders.map((order) => (
                        <tr key={order.id}>
                          <td>{new Date(order.created_at).toLocaleDateString()}</td>
                          <td>{order.order_number || order.tracking_number}</td>
                          <td>{order.items?.length || 0} item(s)</td>
                          <td className="numeric">{formatKsh(order.total)}</td>
                          <td>
                            <Badge variant={order.payment_status === 'PAID' ? 'success' : order.payment_status === 'PENDING' ? 'warning' : 'error'}>
                              {order.payment_status}
                            </Badge>
                          </td>
                          <td>
                            <Badge variant={order.order_status === 'DELIVERED' ? 'success' : order.order_status === 'PENDING_CONFIRMATION' ? 'warning' : 'default'}>
                              {order.order_status}
                            </Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                </div>
              )}
            </TabContent>
          </Tabs>
        </section>
      </main>

      {/* Recharge Modal */}
      {showRechargeModal && (
        <Modal isOpen={showRechargeModal} onClose={() => { setShowRechargeModal(false); setRechargeError(''); setRechargeForm({ amount: '', paymentMethod: 'M-Pesa' }); }}>
          <div className="prepaid-recharge-modal">
            <h2>TOP UP PREPAID ACCOUNT</h2>
            <p className="prepaid-recharge-subtitle">Enter the amount to add to your prepaid wallet.</p>
            <label className="form-label">
              <span>Amount (KES)</span>
              <input
                type="number"
                inputMode="numeric"
                placeholder="100"
                value={rechargeForm.amount}
                onChange={(e) => setRechargeForm({ ...rechargeForm, amount: e.target.value })}
                min="10"
                max="50000"
                required
                disabled={rechargeSubmitting}
              />
            </label>
            <label className="form-label">
              <span>Payment Method</span>
              <select
                value={rechargeForm.paymentMethod}
                onChange={(e) => setRechargeForm({ ...rechargeForm, paymentMethod: e.target.value })}
                disabled={rechargeSubmitting}
              >
                <option value="M-Pesa">M-Pesa</option>
              </select>
            </label>
            {rechargeError && <p className="form-error" role="alert">{rechargeError}</p>}
            <div className="modal-actions">
              <Button variant="ghost" onClick={() => { setShowRechargeModal(false); setRechargeError(''); }}>
                Cancel
              </Button>
              <Button variant="primary" onClick={handleTopUp} disabled={rechargeSubmitting}>
                {rechargeSubmitting ? <Loader2 size={18} className="animate-spin" /> : 'INITIATE PAYMENT'}
              </Button>
            </div>
          </div>
        </Modal>
      )}

      {/* Sign In / Register Modal */}
      {showPinModal && (
        <Modal isOpen={showPinModal} onClose={() => { setShowPinModal(false); setError(''); setPinForm({ fullName: '', email: '', phone: '', pin: '', confirmPin: '' }); }}>
          <div className="prepaid-auth-modal">
            <div className="prepaid-tabs" role="tablist">
              <button role="tab" aria-selected={pinMode === 'login'} className={pinMode === 'login' ? 'active' : ''} onClick={() => setPinMode('login')}>Sign In</button>
              <button role="tab" aria-selected={pinMode === 'register'} className={pinMode === 'register' ? 'active' : ''} onClick={() => setPinMode('register')}>Create Account</button>
            </div>
            {pinMode === 'login' ? (
              <form onSubmit={handleLogin} className="prepaid-phone-form">
                <label htmlFor="wallet-phone" className="form-label">Registered phone number</label>
                <div className="phone-input-wrapper">
                  <span className="phone-prefix">🇰🇪 +254</span>
                  <input
                    id="wallet-phone"
                    type="tel"
                    inputMode="numeric"
                    autoComplete="tel-national"
                    placeholder="Enter your mobile number"
                    value={pinForm.phone}
                    onChange={(e) => setPinForm({ ...pinForm, phone: toKenyanNationalInput(e.target.value) })}
                    required
                    disabled={loading}
                  />
                </div>
                <label htmlFor="wallet-pin" className="form-label">4-digit PIN</label>
                <div className="pin-input-wrapper">
                  <input
                    id="wallet-pin"
                    type={showPin ? 'tel' : 'password'}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    placeholder="PIN"
                    value={pinForm.pin}
                    onChange={(e) => setPinForm({ ...pinForm, pin: e.target.value })}
                    required
                    maxLength={4}
                    disabled={loading}
                  />
                  <button type="button" className="pin-toggle" onClick={() => setShowPin(!showPin)} aria-label={showPin ? 'Hide PIN' : 'Show PIN'}>
                    {showPin ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
                {error && <p className="form-error" role="alert">{error}</p>}
                <button type="submit" className="primary-button" disabled={loading}>
                  {loading ? <Loader2 size={18} className="animate-spin" /> : 'Sign In'}
                </button>
                <p className="prepaid-welcome-note">
                  Don't have an account? <button type="button" className="btn-link" onClick={() => setPinMode('register')}>Create one</button>
                </p>
              </form>
            ) : (
              <form onSubmit={handleRegister} className="prepaid-phone-form">
                <label htmlFor="reg-fullname" className="form-label">Full Name</label>
                <input id="reg-fullname" type="text" autoComplete="name" placeholder="Enter your full name" value={pinForm.fullName} onChange={(e) => setPinForm({ ...pinForm, fullName: e.target.value })} required disabled={loading} />
                <label htmlFor="reg-email" className="form-label">Email Address</label>
                <input id="reg-email" type="email" autoComplete="email" placeholder="Enter your email" value={pinForm.email} onChange={(e) => setPinForm({ ...pinForm, email: e.target.value })} required disabled={loading} />
                <label htmlFor="reg-phone" className="form-label">Mobile Number</label>
                <div className="phone-input-wrapper">
                  <span className="phone-prefix">🇰🇪 +254</span>
                  <input
                    id="reg-phone"
                    type="tel"
                    inputMode="numeric"
                    autoComplete="tel-national"
                    placeholder="Enter your mobile number"
                    value={pinForm.phone}
                    onChange={(e) => setPinForm({ ...pinForm, phone: toKenyanNationalInput(e.target.value) })}
                    required
                    disabled={loading}
                  />
                </div>
                <label htmlFor="reg-pin" className="form-label">Create 4-digit PIN</label>
                <input
                  id="reg-pin"
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  placeholder="PIN"
                  value={pinForm.pin}
                  onChange={(e) => setPinForm({ ...pinForm, pin: e.target.value })}
                  required
                  maxLength={4}
                  minLength={4}
                  disabled={loading}
                />
                <label htmlFor="reg-confirm-pin" className="form-label">Confirm PIN</label>
                <input
                  id="reg-confirm-pin"
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  placeholder="Confirm PIN"
                  value={pinForm.confirmPin}
                  onChange={(e) => setPinForm({ ...pinForm, confirmPin: e.target.value })}
                  required
                  maxLength={4}
                  minLength={4}
                  disabled={loading}
                />
                <label className="form-label checkbox-label">
                  <input type="checkbox" checked={false} onChange={() => {}} required />
                  <span>I agree to the <a href="/terms" target="_blank" rel="noopener noreferrer">Terms &amp; Conditions</a> and <a href="/privacy" target="_blank" rel="noopener noreferrer">Privacy Policy</a></span>
                </label>
                {error && <p className="form-error" role="alert">{error}</p>}
                <button type="submit" className="primary-button" disabled={loading}>
                  {loading ? <Loader2 size={18} className="animate-spin" /> : 'Create Account'}
                </button>
                <p className="prepaid-welcome-note">
                  Already have an account? <button type="button" className="btn-link" onClick={() => setPinMode('login')}>Sign In</button>
                </p>
              </form>
            )}
          </div>
        </Modal>
      )}
    </div>
  )
}