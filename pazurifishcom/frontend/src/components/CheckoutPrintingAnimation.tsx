import { forwardRef, useEffect, useState } from 'react'
import { CheckCircle, XCircle, Loader2, Printer, Eye } from 'lucide-react'
import { formatKenyanPhone } from '../lib/phone'
import { formatKsh } from '../storefront/shared'

export type CheckoutPrintingStatus = 'idle' | 'processing' | 'printing' | 'success' | 'error'

export interface CheckoutPrintingAnimationProps extends React.HTMLAttributes<HTMLDivElement> {
  status: CheckoutPrintingStatus
  orderNumber?: string
  orderItems?: Array<{ name: string; quantity: number; price: number }>
  orderTotal?: number
  orderDiscount?: number
  orderSubtotal?: number
  deliveryFee?: number
  trackingNumber?: string
  paymentStatus?: string
  paymentMethod?: string
  createdAt?: string
  customerName?: string
  customerPhone?: string
  onContinueShopping?: () => void
  onViewOrder?: () => void
  onPrint?: () => void
  showContinueShopping?: boolean
  showViewOrder?: boolean
  showPrint?: boolean
  className?: string
}

export interface CheckoutPrintingAnimationRef {
  reset: () => void
  triggerProcessing: () => void
  triggerSuccess: (orderData?: { orderNumber?: string; items?: Array<{ name: string; quantity: number; price: number }>; total?: number }) => void
  triggerError: (message?: string) => void
}

function classNames(...args: (string | boolean | undefined | null)[]): string {
  return args.filter(Boolean).join(' ')
}

const CheckoutPrintingAnimationComponent = forwardRef<HTMLDivElement, {
  status?: CheckoutPrintingStatus
  orderNumber?: string
  orderItems?: Array<{ name: string; quantity: number; price: number }>
  orderTotal?: number
  orderDiscount?: number
  orderSubtotal?: number
  deliveryFee?: number
  trackingNumber?: string
  paymentStatus?: string
  paymentMethod?: string
  createdAt?: string
  customerName?: string
  customerPhone?: string
  onContinueShopping?: () => void
  onViewOrder?: () => void
  onPrint?: () => void
  showContinueShopping?: boolean
  showViewOrder?: boolean
  showPrint?: boolean
  className?: string
  children?: React.ReactNode
  ref?: React.Ref<{
    reset: () => void
    triggerProcessing: () => void
    triggerSuccess: (orderData?: { orderNumber?: string; items?: Array<{ name: string; quantity: number; price: number }>; total?: number }) => void
    triggerError: (message?: string) => void
  }>
}>(
  ({
    status = 'idle',
    orderNumber,
    orderItems,
    orderTotal,
    orderDiscount,
    orderSubtotal,
    deliveryFee,
    trackingNumber,
    paymentStatus,
    paymentMethod,
    createdAt,
    customerName,
    customerPhone,
    onContinueShopping,
    onViewOrder,
    onPrint,
    showContinueShopping = true,
    showViewOrder = true,
    showPrint = true,
    className,
    children,
    ...props
  }, ref) => {
    const [internalStatus, setInternalStatus] = useState<CheckoutPrintingStatus>(status)
    const [showAnimation, setShowAnimation] = useState(false)
    const [printerStage, setPrinterStage] = useState<'processing' | 'printing' | 'complete'>(
      status === 'success' ? 'complete' : status === 'printing' ? 'printing' : 'processing',
    )

    useEffect(() => {
      if (ref) {
        ref.current = {
          reset: () => {
            setInternalStatus('idle')
            setShowAnimation(false)
            setPrinterStage('processing')
          },
          triggerProcessing: () => {
            setInternalStatus('processing')
          },
          triggerSuccess: (orderData) => {
            if (orderData?.orderNumber) {
              // Could update orderNumber here if needed
            }
            setInternalStatus('success')
          },
          triggerError: (message) => {
            setInternalStatus('error')
          },
        }
      }
    }, [ref])

    useEffect(() => {
      setInternalStatus(status)
    }, [status])

    useEffect(() => {
      if (status === 'processing') {
        setPrinterStage('processing')
        return
      }
      if (status === 'printing') {
        setPrinterStage('printing')
        return
      }
      if (status === 'success') {
        setPrinterStage('complete')
        const timer = window.setTimeout(() => setPrinterStage('complete'), 1800)
        return () => window.clearTimeout(timer)
      }
      setPrinterStage('processing')
    }, [status])

    useEffect(() => {
      if (internalStatus === 'processing' || internalStatus === 'printing' || internalStatus === 'success' || internalStatus === 'error') {
        setShowAnimation(true)
      } else {
        setShowAnimation(false)
      }
    }, [internalStatus])

    const effectiveStatus = status !== 'idle' ? status : internalStatus

    if (effectiveStatus === 'idle' && !showAnimation) {
      return null
    }

    const isProcessing = effectiveStatus === 'processing'
    const isPrinting = effectiveStatus === 'printing'
    const isSuccess = effectiveStatus === 'success'
    const isError = effectiveStatus === 'error'

    const baseClasses = 'checkout-printing-overlay fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-in fade-in duration-200'
    const modalClasses = 'checkout-printing-dialog relative w-full max-w-md bg-white dark:bg-gray-900 rounded-2xl shadow-2xl overflow-hidden animate-in zoom-in-95 slide-in-from-bottom-4 duration-300 ease-out'
    const buttonBaseClasses = 'flex-1 btn-new py-3'

    return (
      <div
        className={classNames(baseClasses, 'animate-in fade-in duration-200', className)}
        role="dialog"
        aria-modal="true"
        aria-labelledby={isSuccess ? 'success-title' : isError ? 'error-title' : isPrinting ? 'printing-title' : 'processing-title'}
        {...props}
      >
        <div
          className={classNames(modalClasses, 'animate-in zoom-in-95 slide-in-from-bottom-4 duration-300 ease-out')}
        >
          <div
            className={classNames('checkout-printing-header', 'animate-in fade-in duration-200')}
            style={{ minHeight: isProcessing || isPrinting ? '320px' : 'auto', display: 'flex', alignItems: 'center', justifyContent: 'center', overflow: 'hidden' }}
          >
            {isProcessing && (
              <div className="checkout-printing-printer" data-stage="processing" role="status" aria-live="polite">
                <div className="checkout-printing-machine">
                  <div className="checkout-printing-header-bar">
                    <span className="checkout-printing-status">
                      <Loader2 className="checkout-printing-spinner" size={18} aria-hidden="true" />
                      Processing your order
                    </span>
                    <span className="checkout-printing-light" aria-hidden="true" />
                  </div>
                  <div className="checkout-printing-screen">
                    <span>PLEASE WAIT</span>
                    <strong>{orderNumber || 'PAZURI FISH'}</strong>
                  </div>
                  <div className="checkout-printing-slot" aria-hidden="true" />
                </div>
                <div className="checkout-printing-paper checkout-printing-paper-processing">
                  <img src="/images/Modern Blue and Orange Fish Logo.png" alt="" />
                  <strong>Pazuri Fish</strong>
                  <small>Fresh Delivery Every Day</small>
                  <div className="checkout-printing-placeholder">
                    <span>Processing order...</span>
                    <span>--------------------</span>
                  </div>
                </div>
              </div>
            )}

            {isPrinting && (
              <div className="checkout-printing-printer" data-stage="printing" role="status" aria-live="polite">
                <div className="checkout-printing-machine">
                  <div className="checkout-printing-header-bar">
                    <span className="checkout-printing-status">
                      <Loader2 className="checkout-printing-spinner" size={18} aria-hidden="true" />
                      Printing your receipt
                    </span>
                    <span className="checkout-printing-light" aria-hidden="true" />
                  </div>
                  <div className="checkout-printing-screen">
                    <span>PRINTING...</span>
                    <strong>{orderNumber || 'PAZURI FISH'}</strong>
                  </div>
                  <div className="checkout-printing-slot" aria-hidden="true" />
                </div>
                <div className="checkout-printing-paper">
                  <img src="/images/Modern Blue and Orange Fish Logo.png" alt="" />
                  <strong>Pazuri Fish</strong>
                  <small>Fresh Delivery Every Day</small>
                  <div className="checkout-printing-receipt">
                    <span>Order</span>
                    <strong className="numeric">{orderNumber}</strong>
                    {orderItems?.map((item, index) => (
                      <div key={`${item.name}-${index}`}>
                        <span>{item.quantity}x {item.name}</span>
                        <strong className="numeric">{formatKsh(item.price * item.quantity)}</strong>
                      </div>
                    ))}
                    {orderDiscount !== undefined && orderDiscount > 0 && (
                      <div><span>Discount</span><strong className="numeric">−{formatKsh(orderDiscount)}</strong></div>
                    )}
                    {deliveryFee !== undefined && (
                      <div><span>Delivery fee</span><strong className="numeric">{formatKsh(deliveryFee)}</strong></div>
                    )}
                    <div className="checkout-printing-receipt-total">
                      <span>Total</span>
                      <strong className="numeric">{orderTotal === undefined ? '' : formatKsh(orderTotal)}</strong>
                    </div>
                    <small>Payment: {paymentStatus || 'PENDING'}</small>
                    {paymentStatus === 'PENDING' && (
                      <small>Payment is pending confirmation; this is not a payment receipt.</small>
                    )}
                  </div>
                </div>
              </div>
            )}

            {isSuccess && (
              <h2 id="success-title" className="checkout-printing-title">
                Order Placed Successfully!
              </h2>
            )}

            {isError && (
              <div className="flex flex-col items-center gap-4" role="alert">
                <div className="relative">
                  <div className="absolute inset-0 rounded-full bg-red-100 dark:bg-red-900/30 animate-pulse" aria-hidden="true" />
                  <XCircle className="h-16 w-16 text-red-600 dark:text-red-400 relative z-10" aria-hidden="true" />
                </div>
                <div className="text-center">
                  <h2 id="error-title" className="text-2xl font-bold text-gray-900 dark:text-white">
                    Order Failed
                  </h2>
                  <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">
                    Something went wrong. Please try again.
                  </p>
                </div>
              </div>
            )}
          </div>

          {(isSuccess && orderItems && orderItems.length > 0) && (
            <div className="border-t border-gray-100 dark:border-gray-700 px-6 py-4">
              <h3 className="text-sm font-semibold text-gray-900 dark:text-white mb-3">Order Summary</h3>
              <div className="space-y-2 max-h-48 overflow-y-auto">
                {orderItems.map((item, index) => (
                  <div key={index} className="flex items-center justify-between text-sm">
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="numeric text-gray-500 dark:text-gray-400">{item.quantity}x</span>
                      <span className="truncate text-gray-900 dark:text-white">{item.name}</span>
                    </div>
                    <span className="numeric font-medium text-gray-900 dark:text-white whitespace-nowrap">
                      {formatKsh(item.price * item.quantity)}
                    </span>
                  </div>
                ))}
                {orderTotal !== undefined && (
                  <>
                  {orderDiscount !== undefined && orderDiscount > 0 && (
                    <div className="flex justify-between text-sm">
                      <span className="text-gray-600 dark:text-gray-400">Discount</span>
                      <span className="numeric text-gray-900 dark:text-white">−{formatKsh(orderDiscount)}</span>
                    </div>
                  )}
                  <div className="pt-2 border-t border-gray-100 dark:border-gray-700 flex justify-between font-semibold">
                    <span className="text-gray-900 dark:text-white">Total</span>
                    <span className="numeric text-gray-900 dark:text-white">{formatKsh(orderTotal)}</span>
                  </div>
                  </>
                )}
              </div>
            </div>
          )}

          {isSuccess && orderNumber && (
            <section className="receipt-print-content" aria-label="Order confirmation">
              <img src="/images/Modern Blue and Orange Fish Logo.png" alt="" />
              <h1>Pazuri Fish</h1>
              <p>Fresh Delivery Every Day</p>
              <h2>{paymentStatus === 'COMPLETED' ? 'Sales receipt' : 'Order confirmation'}</h2>
              <dl>
                <div><dt>Order number</dt><dd className="numeric">{orderNumber}</dd></div>
                {trackingNumber && <div><dt>Tracking number</dt><dd className="numeric">{trackingNumber}</dd></div>}
                <div><dt>Date</dt><dd className="numeric">{createdAt ? new Date(createdAt).toLocaleString('en-KE') : new Date().toLocaleString('en-KE')}</dd></div>
                {customerName && <div><dt>Customer</dt><dd>{customerName}</dd></div>}
                {customerPhone && <div><dt>Phone</dt><dd className="phone-number">{formatKenyanPhone(customerPhone)}</dd></div>}
                {orderDiscount !== undefined && orderDiscount > 0 && <div><dt>Discount</dt><dd className="numeric">−{formatKsh(orderDiscount)}</dd></div>}
                {orderSubtotal !== undefined && <div><dt>Subtotal</dt><dd className="numeric">{formatKsh(orderSubtotal)}</dd></div>}
                {deliveryFee !== undefined && <div><dt>Delivery fee</dt><dd className="numeric">{formatKsh(deliveryFee)}</dd></div>}
                <div><dt>Payment status</dt><dd>{paymentStatus || 'PENDING'}</dd></div>
                {paymentMethod && <div><dt>Payment method</dt><dd>{paymentMethod}</dd></div>}
              </dl>
              <ul>
                {orderItems?.map((item, index) => (
                  <li key={`${item.name}-${index}`}>
                    <span>{item.name} × <span className="numeric">{item.quantity}</span></span>
                    <span className="numeric">{formatKsh(item.price * item.quantity)}</span>
                  </li>
                ))}
              </ul>
              <p className="receipt-print-total"><strong>Total</strong><strong className="numeric">{orderTotal === undefined ? '' : formatKsh(orderTotal)}</strong></p>
              {paymentStatus === 'PENDING' && <p className="receipt-print-note">Payment is pending confirmation; this is not a payment receipt.</p>}
            </section>
          )}

          <div className="checkout-printing-actions">
            {showPrint && onPrint && (
              <button
                type="button"
                onClick={onPrint}
                className={classNames('checkout-printing-btn checkout-printing-btn-secondary', buttonBaseClasses)}
              >
                <Printer size={18} aria-hidden="true" />
                {paymentStatus === 'COMPLETED' ? 'Print receipt' : 'Print confirmation'}
              </button>
            )}
            {showViewOrder && onViewOrder && (
              <button
                type="button"
                onClick={onViewOrder}
                className={classNames('checkout-printing-btn checkout-printing-btn-primary', buttonBaseClasses)}
              >
                <Eye size={18} aria-hidden="true" />
                View Order Details
              </button>
            )}
            {showContinueShopping && onContinueShopping && (
              <button
                type="button"
                onClick={onContinueShopping}
                className={classNames('checkout-printing-btn checkout-printing-btn-secondary', buttonBaseClasses)}
              >
                Continue Shopping
              </button>
            )}
          </div>
        </div>
      </div>
    )
  }
)

export const CheckoutPrintingAnimation = CheckoutPrintingAnimationComponent
