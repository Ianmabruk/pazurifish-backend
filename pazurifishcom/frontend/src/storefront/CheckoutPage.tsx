import { useEffect, useState, useRef } from 'react'
import { Tag, ShoppingCart, MapPin, EyeOff, Eye } from 'lucide-react'
import { useNavigate, useSearchParams, useLocation } from 'react-router-dom'
import PazuriBrand from '../components/PazuriBrand/PazuriBrand.jsx'
import {
  formatKsh,
  formatPercentage,
  getProductPricing,
  localImage,
} from './shared'
import { Button, LoadingState, EmptyState, ProductCard } from '../components/SharedComponents'
import { apiUrl, publicApi } from './shared'

export default function CheckoutPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const requestedOrder = new URLSearchParams(location.search).get('order') || ''
  const [orders, setOrders] = useState<any[]>([])
  const [newOrdersCount, setNewOrdersCount] = useState(0)
  const [status, setStatus] = useState('')
  const [orderSearch, setOrderSearch] = useState(requestedOrder)
  const [loading, setLoading] = useState(false)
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
  const lastSeenOrderId = useRef<number | null>(null)

  // Step 1: Customer information state
  const [checkoutForm, setCheckoutForm] = useState({
    name: '',
    phone: '',
  })

  // Step 2: Destination information state
  const [selectedDestination, setSelectedDestination] = useState<{
    place_id?: string
    display_name?: string
    latitude?: number
    longitude?: number
    address?: string
    corridor?: string
    zone_name?: string
    zone_fee?: number
    zone_type?: string
  }>({})

  // Step 2: Autocomplete search state
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState<any[]>([])
  const [searchLoading, setSearchLoading] = useState(false)

  // Step 3: Delivery calculation state
  const [deliveryCalculation, setDeliveryCalculation] = useState<{
    success: boolean
    zone_name?: string
    zone_fee?: number
    zone_type?: string
    delivery_arrangement?: string
    error?: string
  }>({})

  useEffect(() => {
    const handleStorage = (event: any) => {
      if (event.key === 'pazuri-cart-v1') {}
    }
    window.addEventListener('storage', handleStorage)
    return () => window.removeEventListener('storage', handleStorage)
  }, [])

  useEffect(() => {
    const handleLocationChange = () => {
      const pathname = location.pathname
    }
    return () => {}
  }, [location])

  const addToCart = (product: any) => {
    const stockAvailable = Number(product.stock_quantity ?? 0)
    if (product.is_available === false || stockAvailable <= 0) {
      window.alert(`${product.name} is currently unavailable.`)
      return
    }
  }

  const calculateDelivery = async () => {
    if (!selectedDestination.latitude || !selectedDestination.longitude) {
      setDeliveryCalculation({
        success: false,
        error: 'No location selected. Please search for a location first.'
      })
      return
    }
    try {
      const response: any = await publicApi.delivery.calculate({
        latitude: selectedDestination.latitude,
        longitude: selectedDestination.longitude,
        destination_name: selectedDestination.display_name || '',
        destination_address: selectedDestination.address || ''
      })
      setDeliveryCalculation({
        success: true,
        zone_name: response.zone_name || selectedDestination.display_name || 'Unknown',
        zone_fee: response.delivery_fee || 0,
        zone_type: response.destination_type || selectedDestination.zone_type || 'unknown',
        delivery_arrangement: response.delivery_fee > 0 ? 'Delivery' : 'Pickup',
        error: null
      })
    } catch (error: any) {
      setDeliveryCalculation({
        success: false,
        error: error instanceof Error ? error.message : 'Unable to calculate delivery. Please try again.'
      })
    }
  }

  const handleSearch = async (term: string) => {
    const t = term.toLowerCase().trim()
    if (!t) {
      setSearchResults([])
      setSearchLoading(false)
      return
    }
    setSearchLoading(true)
    try {
      const data: any = await publicApi.delivery.search(t, 8)
      setSearchResults(data.suggestions ?? [])
    } catch (error) {
      setSearchResults([])
    } finally {
      setSearchLoading(false)
    }
  }

  return (
    <div>
      {/* Step 1: Customer Information */}
      <section className="checkout-section">
        <h2>Customer Information</h2>
        <div className="checkout-fields">
          <label>
            <span>Full Name</span>
            <input
              type="text"
              placeholder="Enter your full name"
              autoComplete="name"
              value={checkoutForm.name}
              onChange={(event) => setCheckoutForm({ ...checkoutForm, name: event.target.value })}
              required
            />
          </label>
          <label>
            <span>Mobile Number</span>
            <div className="phone-input-wrapper">
              <span className="phone-prefix">🇰🇪 +254</span>
              <input
                type="tel"
                inputMode="numeric"
                autoComplete="tel-national"
                placeholder="Enter your M-Pesa or mobile number"
                value={checkoutForm.phone}
                onChange={(event) => setCheckoutForm({ ...checkoutForm, phone: event.target.value })}
              />
            </div>
          </label>
        </div>
      </section>

      {/* Step 2: Destination Information */}
      <section className="checkout-section">
        <h2>Delivery Location</h2>
        <div className="checkout-fields">
          <label>
            <span>Delivery Location</span>
            <input
              type="text"
              placeholder="Enter destination (building, area, or landmark)"
              autoComplete="address-line1"
              value={searchQuery}
              onChange={(event) => handleSearch(event.target.value)}
            />
            {searchLoading && <p>Searching…</p>}
            {searchResults.length > 0 && !searchLoading ? (
              <ul className="suggestions-list">
                {searchResults.map((s: any) => (
                  <li
                    key={s.place_id}
                    onClick={() => {
                      setSelectedDestination({
                        place_id: s.place_id,
                        display_name: s.display_name,
                        latitude: s.latitude,
                        longitude: s.longitude,
                        address: s.display_name,
                        zone_type: s.address_type
                      })
                      setSearchQuery('')
                      setSearchResults([])
                      setSearchLoading(false)
                      calculateDelivery()
                    }}
                  >
                    <span>{s.display_name}</span>
                    <small>{s.address_type || ''}</small>
                  </li>
                ))}
              </ul>
            ) : null}
          </label>
          <div className="house-details-row">
            <label>
              <span>House Number / Building / Apartment Details</span>
              <input
                type="text"
                placeholder="e.g., Apt 3B, Green Villa, 2nd Floor"
                value={selectedDestination.address || ''}
                onChange={(event) => setSelectedDestination({
                  ...selectedDestination,
                  address: event.target.value
                })}
              />
            </label>
          </div>
        </div>
      </section>

      {/* Step 3: Delivery Calculation */}
      {deliveryCalculation.success && (
        <div className="delivery-results">
          <span>Zone: {deliveryCalculation.zone_name || 'N/A'}</span>
          <span style={{ marginLeft: '1rem' }}>KSh {deliveryCalculation.zone_fee || 0}</span>
          <span style={{ marginLeft: '1rem' }}>{deliveryCalculation.delivery_arrangement || 'Delivery'}</span>
        </div>
      )}
      {deliveryCalculation.error && (
        <p style={{ color: 'var(--error)' }}>{deliveryCalculation.error}</p>
      )}

      {/* Prepaid & Loyalty Advertisement */}
      <section className="checkout-advertisement">
        <div className="advertisement-container">
          <div className="ad-box ad-prepaid">
            <div className="ad-icon"><Tag size={24} /></div>
            <h3>Pazuri Fish Prepaid Account</h3>
            <p>Save time on future purchases. Load your prepaid account and earn bonus points on every purchase.</p>
            <a href="/account" className="ad-link">Manage your account</a>
          </div>
          <div className="ad-box ad-loyalty">
            <div className="ad-icon"><ShoppingCart size={24} /></div>
            <h3>Pazuri Fish Loyalty Programme</h3>
            <p>Earn points on every qualifying purchase and redeem them for discounts on future orders.</p>
            <a href="/account" className="ad-link">View loyalty details</a>
          </div>
        </div>
      </section>

      {/* Step 4: Order Summary */}
      <section className="checkout-section">
        <h2>Order Summary</h2>
        <div className="order-summary">
          <p>Items in basket: {/* totalItems */}</p>
          <p>Subtotal: KSh {/* subtotal */}</p>
          <p>Delivery/Pickup: KSh {/* deliveryCalculation.zone_fee || 0 */}</p>
          <p>Order Total: KSh {/* payableBeforePrepaid */}</p>
        </div>
      </section>
    </div>
  )
}