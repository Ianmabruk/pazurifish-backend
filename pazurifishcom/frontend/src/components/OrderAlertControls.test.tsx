import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import OrderAlertControls from './OrderAlertControls'
import { adminApi } from '../lib/api'

vi.mock('../lib/api', () => ({
  adminApi: {
    orders: {
      latest: vi.fn(),
    },
  },
  isUnauthorizedError: () => false,
}))

describe('OrderAlertControls', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.clearAllMocks()
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
  })

  it('uses the first order cursor as a baseline and announces only later orders', async () => {
    vi.mocked(adminApi.orders.latest)
      .mockResolvedValueOnce({ latestOrderId: 10, newOrdersCount: 0 })
      .mockResolvedValueOnce({ latestOrderId: 11, newOrdersCount: 1 })
      .mockResolvedValue({ latestOrderId: 11, newOrdersCount: 0 })
    const onNewOrders = vi.fn()

    render(
      <OrderAlertControls
        token="admin-token"
        onNewOrders={onNewOrders}
        onUnauthorized={vi.fn()}
      />,
    )

    await act(async () => {
      await Promise.resolve()
      await Promise.resolve()
    })
    expect(adminApi.orders.latest).toHaveBeenNthCalledWith(1, 'admin-token', undefined)
    expect(onNewOrders).not.toHaveBeenCalled()

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000)
    })

    expect(adminApi.orders.latest).toHaveBeenNthCalledWith(2, 'admin-token', 10)
    expect(onNewOrders).toHaveBeenCalledTimes(1)
    expect(screen.getByText('1 new order')).toBeTruthy()
  })
})
