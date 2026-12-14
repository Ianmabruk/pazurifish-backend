import { forwardRef, useImperativeHandle } from 'react'
import { CheckCircle, XCircle, Printer, Eye } from 'lucide-react'
import { formatKenyanPhone } from '../lib/phone'
import { formatKsh } from '../storefront/shared'

export type CheckoutPrintingStatus = 'idle' | 'pending' | 'processing' | 'printing' | 'success' | 'error'

export interface CheckoutPrintingAnimationProps extends React.HTMLAttributes<HTMLDivElement> {
  status: CheckoutPrintingStatus
  orderNumber?: string
  orderItems?: Array<{ name: string; quantity: number; price: number }>
  orderTotal?: number
  orderDiscount?: number
  orderSubtotal?: number
  deliveryFee?: number
  trackingNumber?: string
  orderStatus?: string
  resultMessage?: string
  continueLabel?: string
  createdAt?: string
  customerName?: string
  customerPhone?: string
  onContinueShopping?: () => void
  onViewOrder?: () => void
  onPrint?: () => void
  showContinueShopping?: boolean
  showViewOrder?: boolean
  showPrint?: boolean
  viewOrderLabel?: string
  className?: string
}

export interface CheckoutPrintingAnimationRef {
  reset: () => void
  triggerProcessing: () => void
  triggerSuccess: () => void
  triggerError: () => void
}

const CheckoutPrintingAnimationComponent = forwardRef<CheckoutPrintingAnimationRef, CheckoutPrintingAnimationProps>(({
  status,
  orderNumber,
  orderItems,
  orderTotal,
  orderDiscount,
  orderSubtotal,
  deliveryFee,
  trackingNumber,
  orderStatus,
  resultMessage,
  continueLabel,
  createdAt,
  customerName,
  customerPhone,
  onContinueShopping,
  onViewOrder,
  onPrint,
  showContinueShopping = true,
  showViewOrder = true,
  showPrint = true,
  viewOrderLabel = 'TRACK MY ORDER',
  className,
  ...props
}, ref) => {
  useImperativeHandle(ref, () => ({
    reset: () => undefined,
    triggerProcessing: () => undefined,
    triggerSuccess: () => undefined,
    triggerError: () => undefined,
  }), [])

  if (status === 'idle') return null

  const isSuccess = status === 'success'
  const isError = status === 'error'
  const isPending = status === 'pending' || status === 'processing'
  return (
    <div className={`checkout-printing-overlay ${className || ''}`} role="dialog" aria-modal="true" aria-labelledby="checkout-result-title" {...props}>
      <div className="checkout-printing-dialog">
        <div className="checkout-printing-result">
          {isError ? <XCircle className="checkout-result-icon error" size={44} aria-hidden="true" /> : isPending ? <span className="checkout-result-loader" role="status" aria-label="Processing order" /> : <CheckCircle className="checkout-result-icon" size={44} aria-hidden="true" />}
          <p className="checkout-printing-eyebrow">Pazuri Fish</p>
          <h2 id="checkout-result-title">
            {isError ? 'Order could not be completed' : isPending ? 'Processing your order' : 'ORDER PLACED SUCCESSFULLY!'}
          </h2>
          {isSuccess ? (
            <p className="checkout-result-message">
              Thank you for ordering from Pazuri Fish. Your order has been received successfully. Our team will contact you shortly to confirm your order and arrange the next steps.
            </p>
          ) : null}
          {orderNumber ? <p className="checkout-result-order">Order reference <strong>{orderNumber}</strong></p> : null}
          {resultMessage && (isError || isPending) ? <p className="checkout-result-payment" role="status">{resultMessage}</p> : null}
          {isSuccess && (
            <div className="checkout-result-summary">
              {orderItems?.map((item, index) => (
                <div key={`${item.name}-${index}`}><span>{item.quantity} x {item.name}</span><strong>{formatKsh(item.price * item.quantity)}</strong></div>
              ))}
              {deliveryFee !== undefined && deliveryFee > 0 ? <div><span>Delivery</span><strong>{formatKsh(deliveryFee)}</strong></div> : null}
              {orderDiscount ? <div><span>Discount</span><strong>-{formatKsh(orderDiscount)}</strong></div> : null}
              {orderSubtotal !== undefined ? <div><span>Subtotal</span><strong>{formatKsh(orderSubtotal)}</strong></div> : null}
              {orderTotal !== undefined ? <div className="checkout-result-total"><span>Total</span><strong>{formatKsh(orderTotal)}</strong></div> : null}
              {orderStatus ? <p>Order status: <strong>{orderStatus.replaceAll('_', ' ')}</strong></p> : null}
            </div>
          )}
          {(customerName || customerPhone) ? <p className="checkout-result-customer">{customerName ? `${customerName} · ` : ''}{customerPhone ? formatKenyanPhone(customerPhone) : ''}</p> : null}
          {trackingNumber ? <p className="checkout-result-tracking">Tracking: <strong>{trackingNumber}</strong></p> : null}
          {createdAt ? <p className="checkout-result-date">{new Date(createdAt).toLocaleString()}</p> : null}
        </div>
        <div className="checkout-printing-actions">
          {isSuccess && showPrint ? <button type="button" onClick={() => onPrint?.()}><Printer size={18} aria-hidden="true" />Print confirmation</button> : null}
          {isSuccess && showViewOrder ? <button type="button" onClick={() => onViewOrder?.()}><Eye size={18} aria-hidden="true" />{viewOrderLabel}</button> : null}
          {showContinueShopping ? <button type="button" onClick={() => onContinueShopping?.()}>{continueLabel || 'Continue Shopping'}</button> : null}
        </div>
      </div>
    </div>
  )
})

export const CheckoutPrintingAnimation = CheckoutPrintingAnimationComponent
