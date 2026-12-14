import { forwardRef, useEffect, useImperativeHandle, useState } from 'react'
import { CheckCircle, XCircle, Loader2, Printer } from 'lucide-react'
import { formatKenyanPhone } from '../lib/phone'

export type PaymentAnimationStatus = 'idle' | 'pending' | 'success' | 'error'
export type PaymentAnimationFormat = 'lottie' | 'json' | 'gif' | 'svg' | 'video' | 'none'

export interface PaymentSuccessAnimationProps extends React.HTMLAttributes<HTMLDivElement> {
  status: 'idle' | 'pending' | 'success' | 'error'
  animationAsset?: string
  animationFormat?: 'lottie' | 'json' | 'gif' | 'svg' | 'video' | 'none'
  successMessage?: string
  errorMessage?: string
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
  showContinueShopping?: boolean
  showViewOrder?: boolean
  autoCloseDelay?: number
}

export interface PaymentSuccessAnimationRef {
  reset: () => void
  triggerSuccess: (orderData?: { orderNumber?: string; items?: Array<{ name: string; quantity: number; price: number }>; total?: number }) => void
  triggerError: (message?: string) => void
}

function classNames(...args: (string | boolean | undefined | null)[]): string {
  return args.filter(Boolean).join(' ')
}

const PaymentSuccessAnimationComponent = forwardRef<PaymentSuccessAnimationRef, PaymentSuccessAnimationProps>(
  ({
    status = 'idle',
    animationAsset,
    animationFormat = 'none',
    successMessage = 'Order Placed Successfully!',
    errorMessage = 'Payment Failed',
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
    showContinueShopping = true,
    showViewOrder = true,
    autoCloseDelay = 5000,
    className,
    children,
    ...props
  }, ref) => {
    const [internalStatus, setInternalStatus] = useState<'idle' | 'pending' | 'success' | 'error'>(status)
    const [showAnimation, setShowAnimation] = useState(false)
    const [animationLoaded, setAnimationLoaded] = useState(false)
    const [printerStage, setPrinterStage] = useState<'processing' | 'printing' | 'complete'>(
      status === 'success' ? 'printing' : 'processing',
    )

    useImperativeHandle(ref, () => ({
      reset: () => {
        setInternalStatus('idle')
        setShowAnimation(false)
        setAnimationLoaded(false)
      },
      triggerSuccess: () => {
        setInternalStatus('success')
      },
      triggerError: () => {
        setInternalStatus('error')
      },
    }), [])

    useEffect(() => {
      setInternalStatus(status)
    }, [status])

    useEffect(() => {
      if (status === 'pending') {
        setPrinterStage('processing')
        return
      }
      if (status === 'success') {
        setPrinterStage('printing')
        const timer = window.setTimeout(() => setPrinterStage('complete'), 1800)
        return () => window.clearTimeout(timer)
      }
      setPrinterStage('processing')
    }, [status])

    useEffect(() => {
      if (internalStatus === 'success' || internalStatus === 'error') {
        setShowAnimation(true)
        if (animationAsset && (animationFormat === 'lottie' || animationFormat === 'json' || animationFormat === 'gif' || animationFormat === 'video')) {
          setAnimationLoaded(false)
          setTimeout(() => setAnimationLoaded(true), 300)
        } else {
          setAnimationLoaded(true)
        }

        if (internalStatus === 'success' && autoCloseDelay > 0) {
          const timer = setTimeout(() => {
            if (onContinueShopping) onContinueShopping()
          }, autoCloseDelay)
          return () => clearTimeout(timer)
        }
      } else {
        setShowAnimation(false)
        setAnimationLoaded(false)
      }
    }, [internalStatus, animationAsset, animationFormat, autoCloseDelay, onContinueShopping])

    const effectiveStatus = status !== 'idle' ? status : internalStatus

    if (effectiveStatus === 'idle' && !showAnimation) {
      return null
    }

    const isSuccess = effectiveStatus === 'success'
    const isError = effectiveStatus === 'error'
    const isPending = effectiveStatus === 'pending'

    const baseClasses = 'payment-success-overlay fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200'
    const modalClasses = 'payment-success-dialog relative w-full max-w-md bg-white dark:bg-gray-900 rounded-2xl shadow-2xl overflow-hidden animate-in zoom-in-95 slide-in-from-bottom-4 duration-300 ease-out'
    const headerClasses = 'payment-success-header relative px-6 py-8 bg-gradient-to-b from-primary-50 to-white dark:from-gray-800 dark:to-gray-900 border-b border-gray-100 dark:border-gray-700'
    const buttonBaseClasses = 'flex-1 btn py-3'

    return (
      <div
        className={classNames(baseClasses, 'animate-in fade-in duration-200', className)}
        role="dialog"
        aria-modal="true"
        aria-labelledby={isSuccess ? 'success-title' : isError ? 'error-title' : 'pending-title'}
        {...props}
      >
        <div
          className={classNames(modalClasses, 'animate-in zoom-in-95 slide-in-from-bottom-4 duration-300 ease-out')}
        >
          <div
            className={classNames(headerClasses, 'animate-in fade-in duration-200')}
            style={{ minHeight: '320px', display: 'flex', alignItems: 'center', justifyContent: 'center', overflow: 'hidden' }}
          >
            {isSuccess && (
              <h2 id="success-title" className="payment-success-title">
                {successMessage}
              </h2>
            )}
            {(isPending || (isSuccess && showAnimation)) && (
              <div className="checkout-printer" data-stage={isPending ? 'processing' : printerStage} role="status" aria-live="polite">
                <div className="checkout-printer-machine">
                  <div className="checkout-printer-header">
                    <span className="checkout-printer-status">
                      {isPending ? <Loader2 className="checkout-printer-spinner" size={18} aria-hidden="true" /> : printerStage === 'complete'
                        ? <CheckCircle size={18} aria-hidden="true" />
                        : <Loader2 className="checkout-printer-spinner" size={18} aria-hidden="true" />}
                      {isPending
                        ? 'Processing your order'
                        : printerStage === 'printing'
                          ? 'Printing your receipt'
                          : 'Order complete'}
                    </span>
                    <span className="checkout-printer-light" aria-hidden="true" />
                  </div>
                  <div className="checkout-printer-screen">
                    <span>{isPending ? 'PLEASE WAIT' : printerStage === 'complete' ? 'READY' : 'PRINTING...'}</span>
                    <strong>{orderNumber || 'PAZURI FISH'}</strong>
                  </div>
                  <div className="checkout-printer-slot" aria-hidden="true" />
                </div>
                <div className={isPending ? 'checkout-printer-paper checkout-printer-paper-processing' : 'checkout-printer-paper'}>
                  <img src="/images/Modern Blue and Orange Fish Logo.png" alt="" />
                  <strong>Pazuri Fish</strong>
                  <small>Fresh Delivery Every Day</small>
                  {isPending ? (
                    <div className="checkout-printer-placeholder">
                      <span>Processing order...</span>
                      <span>--------------------</span>
                    </div>
                  ) : (
                    <div className="checkout-printer-receipt">
                      <span>Order</span>
                      <strong className="numeric">{orderNumber}</strong>
                      {orderItems?.map((item, index) => (
                        <div key={`${item.name}-${index}`}>
                          <span>{item.quantity}x {item.name}</span>
                          <strong className="numeric">{formatPrice(item.price * item.quantity)}</strong>
                        </div>
                      ))}
                      {orderDiscount !== undefined && orderDiscount > 0 && (
                        <div><span>Discount</span><strong className="numeric">-{formatPrice(orderDiscount)}</strong></div>
                      )}
                      {deliveryFee !== undefined && (
                        <div><span>Delivery fee</span><strong className="numeric">{formatPrice(deliveryFee)}</strong></div>
                      )}
                      <div className="checkout-printer-receipt-total">
                        <span>Total</span>
                        <strong className="numeric">{orderTotal === undefined ? '' : formatPrice(orderTotal)}</strong>
                      </div>
                      <small>Payment: {paymentStatus || 'PENDING'}</small>
                      {paymentStatus === 'PENDING' && (
                        <small>Payment is pending confirmation; this is not a payment receipt.</small>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )}

            {isError && showAnimation && (
              <div className="flex flex-col items-center gap-4" role="alert">
                <div className="relative">
                  <div className="absolute inset-0 rounded-full bg-red-100 dark:bg-red-900/30 animate-pulse" aria-hidden="true" />
                  <XCircle className="h-16 w-16 text-red-600 dark:text-red-400 relative z-10" aria-hidden="true" />
                </div>
                <div className="text-center">
                  <h2 id="error-title" className="text-2xl font-bold text-gray-900 dark:text-white">
                    Payment Failed
                  </h2>
                  <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">
                    {errorMessage}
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
                      {formatPrice(item.price * item.quantity)}
                    </span>
                  </div>
                ))}
                {orderTotal !== undefined && (
                  <>
                  {orderDiscount !== undefined && orderDiscount > 0 && (
                    <div className="flex justify-between text-sm">
                      <span className="text-gray-600 dark:text-gray-400">Discount</span>
                      <span className="numeric text-gray-900 dark:text-white">−{formatPrice(orderDiscount)}</span>
                    </div>
                  )}
                  <div className="pt-2 border-t border-gray-100 dark:border-gray-700 flex justify-between font-semibold">
                    <span className="text-gray-900 dark:text-white">Total</span>
                    <span className="numeric text-gray-900 dark:text-white">{formatPrice(orderTotal)}</span>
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
                {orderDiscount !== undefined && orderDiscount > 0 && <div><dt>Discount</dt><dd className="numeric">−{formatPrice(orderDiscount)}</dd></div>}
                {orderSubtotal !== undefined && <div><dt>Subtotal</dt><dd className="numeric">{formatPrice(orderSubtotal)}</dd></div>}
                {deliveryFee !== undefined && <div><dt>Delivery fee</dt><dd className="numeric">{formatPrice(deliveryFee)}</dd></div>}
                <div><dt>Payment status</dt><dd>{paymentStatus || 'PENDING'}</dd></div>
                {paymentMethod && <div><dt>Payment method</dt><dd>{paymentMethod}</dd></div>}
              </dl>
              <ul>
                {orderItems?.map((item, index) => (
                  <li key={`${item.name}-${index}`}>
                    <span>{item.name} × <span className="numeric">{item.quantity}</span></span>
                    <span className="numeric">{formatPrice(item.price * item.quantity)}</span>
                  </li>
                ))}
              </ul>
              <p className="receipt-print-total"><strong>Total</strong><strong className="numeric">{orderTotal === undefined ? '' : formatPrice(orderTotal)}</strong></p>
              {paymentStatus === 'PENDING' && <p className="receipt-print-note">Payment is pending confirmation; this is not a payment receipt.</p>}
            </section>
          )}

          <div className="px-6 pb-6">
            <div className="flex flex-col sm:flex-row gap-3">
              {isSuccess && orderNumber && (
                <button type="button" onClick={() => window.print()} className="flex-1 btn btn-secondary py-3">
                  <Printer size={18} aria-hidden="true" /> {paymentStatus === 'COMPLETED' ? 'Print receipt' : 'Print confirmation'}
                </button>
              )}
              {showViewOrder && onViewOrder && (
                <button
                  type="button"
                  onClick={onViewOrder}
                  className={classNames('flex-1 btn btn-primary py-3')}
                >
                  View Order Details
                </button>
              )}
              {showContinueShopping && onContinueShopping && (
                <button
                  type="button"
                  onClick={onContinueShopping}
                  className={classNames('flex-1 btn btn-secondary py-3')}
                >
                  Continue Shopping
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    )
  }
)

function renderAnimationAsset(
  asset?: string,
  format?: 'lottie' | 'json' | 'gif' | 'svg' | 'video' | 'none',
  loaded?: boolean
) {
  if (!asset || !format || format === 'none') return null

  switch (format) {
    case 'lottie':
    case 'json':
      return (
        <div className="h-full w-full flex items-center justify-center" data-lottie-src={asset}>
          {loaded ? (
            <div className="text-center text-gray-500 dark:text-gray-400 text-xs">
              Lottie animation: {asset}
            </div>
          ) : (
            <Loader2 className="h-8 w-8 text-primary animate-spin" aria-hidden="true" />
          )}
        </div>
      )

    case 'gif':
      return (
        <img
          src={asset}
          alt="Payment success animation"
          className="h-full w-full object-contain"
          loading="lazy"
        />
      )

    case 'svg':
      return (
        <div className="h-full w-full flex items-center justify-center" dangerouslySetInnerHTML={{ __html: asset }} />
      )

    case 'video':
      return (
        <video
          src={asset}
          autoPlay
          loop
          muted
          playsInline
          className="h-full w-full object-contain"
        />
      )

    default:
      return null
  }
}

function formatPrice(amount: number): string {
  return new Intl.NumberFormat('en-KE', {
    style: 'currency',
    currency: 'KES',
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  }).format(amount)
}

export const PaymentSuccessAnimation = PaymentSuccessAnimationComponent
