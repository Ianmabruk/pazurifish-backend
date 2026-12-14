import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { CheckoutPrintingAnimation } from './CheckoutPrintingAnimation'

describe('CheckoutPrintingAnimation', () => {
  it('renders a pending order confirmation with a tracking action, not a payment receipt', () => {
    render(
      <CheckoutPrintingAnimation
        status="success"
        orderNumber="PF-100"
        trackingNumber="PAZ-100"
        customerName="Jane Customer"
        orderTotal={1200}
        orderStatus="PENDING_CONFIRMATION"
        showContinueShopping={false}
        showPrint={false}
        onPrint={vi.fn()}
      />,
    )

    expect(screen.getByRole('heading', { name: 'ORDER PLACED SUCCESSFULLY!' })).toBeInTheDocument()
    expect(screen.getByText(/Jane Customer/)).toBeInTheDocument()
    expect(screen.getByText('PENDING CONFIRMATION')).toBeInTheDocument()
    expect(screen.queryByText(/payment confirmed/i)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'TRACK MY ORDER' })).toBeInTheDocument()
    expect(screen.queryByText('Printing your receipt')).not.toBeInTheDocument()
  })
})
