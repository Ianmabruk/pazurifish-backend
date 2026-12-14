import { useEffect, useRef, useState } from 'react'
import { Bell, BellOff, VolumeX } from 'lucide-react'
import { adminApi, isUnauthorizedError } from '../lib/api'

interface OrderAlertControlsProps {
  token: string
  onNewOrders: () => void
  onUnauthorized: () => void
}

export default function OrderAlertControls({
  token,
  onNewOrders,
  onUnauthorized,
}: OrderAlertControlsProps) {
  const [soundEnabled, setSoundEnabled] = useState(false)
  const [pendingOrderCount, setPendingOrderCount] = useState(0)
  const [alertError, setAlertError] = useState('')
  const lastSeenOrderId = useRef<number | null>(null)
  const hasBaseline = useRef(false)
  const audioContext = useRef<AudioContext | null>(null)

  useEffect(() => {
    let stopped = false
    let timeout: ReturnType<typeof setTimeout> | undefined

    const poll = async () => {
      try {
        const snapshot = await adminApi.orders.latest(
          token,
          hasBaseline.current ? lastSeenOrderId.current ?? 0 : undefined,
        )
        if (stopped) return

        if (
          !Number.isInteger(snapshot.newOrdersCount) ||
          snapshot.newOrdersCount < 0 ||
          (snapshot.latestOrderId !== null && (!Number.isInteger(snapshot.latestOrderId) || snapshot.latestOrderId < 0))
        ) {
          throw new Error('The order alert service returned invalid data.')
        }

        if (!hasBaseline.current) {
          hasBaseline.current = true
          lastSeenOrderId.current = snapshot.latestOrderId
        } else {
          if (snapshot.newOrdersCount > 0) {
            setPendingOrderCount((count) => count + snapshot.newOrdersCount)
            onNewOrders()
          }
          if (snapshot.latestOrderId !== null && snapshot.latestOrderId > (lastSeenOrderId.current ?? 0)) {
            lastSeenOrderId.current = snapshot.latestOrderId
          }
        }
        setAlertError('')
      } catch (error) {
        if (stopped) return
        if (isUnauthorizedError(error)) {
          stopped = true
          onUnauthorized()
          return
        }
        setAlertError(error instanceof Error ? error.message : 'Order alerts could not be checked.')
      } finally {
        if (!stopped) timeout = setTimeout(() => void poll(), 5000)
      }
    }

    void poll()
    return () => {
      stopped = true
      if (timeout !== undefined) clearTimeout(timeout)
    }
  }, [onNewOrders, onUnauthorized, token])

  useEffect(() => {
    const context = audioContext.current
    if (!soundEnabled || pendingOrderCount === 0 || !context) return

    const ring = () => {
      if (context.state !== 'running') return
      const now = context.currentTime
      const oscillator = context.createOscillator()
      const gain = context.createGain()
      oscillator.type = 'sine'
      oscillator.frequency.setValueAtTime(880, now)
      gain.gain.setValueAtTime(0.0001, now)
      gain.gain.exponentialRampToValueAtTime(0.12, now + 0.025)
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.4)
      oscillator.connect(gain)
      gain.connect(context.destination)
      oscillator.start(now)
      oscillator.stop(now + 0.42)
    }

    ring()
    const interval = setInterval(ring, 1500)
    return () => clearInterval(interval)
  }, [pendingOrderCount, soundEnabled])

  useEffect(() => () => {
    if (audioContext.current) void audioContext.current.close()
  }, [])

  const toggleSound = async () => {
    if (soundEnabled) {
      setSoundEnabled(false)
      try {
        if (audioContext.current) await audioContext.current.suspend()
      } catch (error) {
        setAlertError(error instanceof Error ? error.message : 'Unable to disable sound alerts.')
      }
      return
    }

    try {
      if (typeof window.AudioContext !== 'function') {
        throw new Error('Sound alerts are not supported by this browser.')
      }
      const context = audioContext.current ?? new window.AudioContext()
      audioContext.current = context
      await context.resume()
      setSoundEnabled(true)
      setAlertError('')
    } catch (error) {
      setAlertError(error instanceof Error ? error.message : 'Unable to enable sound alerts.')
    }
  }

  const acknowledgeOrders = () => setPendingOrderCount(0)

  return (
    <div className="admin-alert-controls" role="group" aria-label="Order alerts">
      {pendingOrderCount > 0 && (
        <span className="admin-alert-count" role="status" aria-live="polite">
          {pendingOrderCount} new {pendingOrderCount === 1 ? 'order' : 'orders'}
        </span>
      )}
      <button
        type="button"
        className={`admin-alert-button${soundEnabled ? ' is-enabled' : ''}`}
        aria-label={soundEnabled ? 'Disable order sound alerts' : 'Enable order sound alerts'}
        aria-pressed={soundEnabled}
        title={soundEnabled ? 'Sound alerts are enabled' : 'Enable sound alerts'}
        onClick={() => void toggleSound()}
      >
        {soundEnabled ? <Bell size={18} /> : <BellOff size={18} />}
        <span>{soundEnabled ? 'Sound on' : 'Enable sound'}</span>
      </button>
      {pendingOrderCount > 0 && (
        <button
          type="button"
          className="admin-alert-button admin-alert-stop"
          aria-label="Stop ringing and acknowledge new orders"
          onClick={acknowledgeOrders}
        >
          <VolumeX size={18} />
          <span>Acknowledge</span>
        </button>
      )}
      {alertError && (
        <span className="admin-alert-error" role="alert" title={alertError}>
          Alerts unavailable
        </span>
      )}
    </div>
  )
}
