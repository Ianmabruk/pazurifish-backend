import { useEffect, useState } from 'react'
import { Bell, BellOff, Loader2, RefreshCw, Trash2 } from 'lucide-react'
import { adminApi, type AdminPushDevice, type OrderNotificationDelivery } from '../lib/api'
import { Button } from './SharedComponents'

interface AdminNotificationSettingsProps {
  token: string
}

function decodeVapidKey(value: string) {
  const padded = value + '='.repeat((4 - value.length % 4) % 4)
  const base64 = padded.replace(/-/g, '+').replace(/_/g, '/')
  const raw = window.atob(base64)
  return Uint8Array.from(raw, (character) => character.charCodeAt(0))
}

export default function AdminNotificationSettings({ token }: AdminNotificationSettingsProps) {
  const [enabled, setEnabled] = useState(false)
  const [vapidConfigured, setVapidConfigured] = useState(false)
  const [devices, setDevices] = useState<AdminPushDevice[]>([])
  const [deliveries, setDeliveries] = useState<OrderNotificationDelivery[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const load = async () => {
    const [settingsResponse, devicesResponse, historyResponse] = await Promise.all([
      adminApi.notifications.settings(token),
      adminApi.notifications.devices(token),
      adminApi.notifications.history(token),
    ])
    setEnabled(settingsResponse.enabled)
    setVapidConfigured(settingsResponse.vapid_configured)
    setDevices(Array.isArray(devicesResponse.devices) ? devicesResponse.devices : [])
    setDeliveries(Array.isArray(historyResponse.deliveries) ? historyResponse.deliveries : [])
  }

  useEffect(() => {
    let active = true
    Promise.all([
      adminApi.notifications.settings(token),
      adminApi.notifications.devices(token),
      adminApi.notifications.history(token),
    ]).then(([settingsResponse, devicesResponse, historyResponse]) => {
      if (!active) return
      setEnabled(settingsResponse.enabled)
      setVapidConfigured(settingsResponse.vapid_configured)
      setDevices(Array.isArray(devicesResponse.devices) ? devicesResponse.devices : [])
      setDeliveries(Array.isArray(historyResponse.deliveries) ? historyResponse.deliveries : [])
    }).catch((loadError: unknown) => {
      if (active) setError(loadError instanceof Error ? loadError.message : 'Unable to load notification settings.')
    })
    return () => { active = false }
  }, [token])

  const registerThisDevice = async () => {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
        throw new Error('This browser does not support background push notifications.')
      }
      let permission = Notification.permission
      if (permission === 'default') permission = await Notification.requestPermission()
      if (permission !== 'granted') {
        throw new Error(permission === 'denied'
          ? 'Notifications are blocked in browser settings. Allow them there before registering this device.'
          : 'Notification permission was not granted.')
      }

      const { public_key: publicKey } = await adminApi.notifications.publicKey(token)
      const registration = await navigator.serviceWorker.register('/service-worker.js')
      await navigator.serviceWorker.ready
      let subscription = await registration.pushManager.getSubscription()
      if (!subscription) {
        subscription = await registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: decodeVapidKey(publicKey),
        })
      }
      const subscriptionData = subscription.toJSON()
      if (!subscriptionData.endpoint || !subscriptionData.keys?.p256dh || !subscriptionData.keys?.auth) {
        throw new Error('The browser returned an incomplete push subscription.')
      }
      await adminApi.notifications.registerDevice(
        token,
        subscriptionData,
        `${navigator.platform || 'Browser'} · ${navigator.userAgent.includes('Mobile') ? 'Mobile' : 'Desktop'}`,
      )
      await adminApi.notifications.updateSettings(token, true)
      await load()
      setMessage('This device is registered for new order notifications.')
    } catch (registerError) {
      setError(registerError instanceof Error ? registerError.message : 'Unable to register this device.')
    } finally {
      setBusy(false)
    }
  }

  const toggleNotifications = async () => {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const response = await adminApi.notifications.updateSettings(token, !enabled)
      setEnabled(response.enabled)
      setMessage(response.enabled ? 'New order push notifications are enabled.' : 'New order push notifications are paused.')
    } catch (updateError) {
      setError(updateError instanceof Error ? updateError.message : 'Unable to update notification settings.')
    } finally {
      setBusy(false)
    }
  }

  const removeDevice = async (id: number) => {
    setBusy(true)
    setError('')
    try {
      await adminApi.notifications.removeDevice(token, id)
      await load()
      setMessage('The device subscription was removed.')
    } catch (removeError) {
      setError(removeError instanceof Error ? removeError.message : 'Unable to remove the device.')
    } finally {
      setBusy(false)
    }
  }

  const sendTest = async () => {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const result = await adminApi.notifications.test(token)
      await load()
      setMessage(result.failures.length
        ? `Test push sent to ${result.sent} device(s); ${result.failures.length} delivery failed.`
        : `Test push sent to ${result.sent} device(s).`)
    } catch (testError) {
      setError(testError instanceof Error ? testError.message : 'Unable to send a test notification.')
    } finally {
      setBusy(false)
    }
  }

  const retryDelivery = async (id: number) => {
    setBusy(true)
    setError('')
    try {
      await adminApi.notifications.retry(token, id)
      await load()
      setMessage('Notification retry succeeded.')
    } catch (retryError) {
      setError(retryError instanceof Error ? retryError.message : 'Notification retry failed.')
      await load().catch((loadError: unknown) => {
        console.error('Unable to refresh notification history after retry failure.', loadError)
      })
    } finally {
      setBusy(false)
    }
  }

  const refresh = async () => {
    setError('')
    try {
      await load()
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : 'Unable to refresh notification history.')
    }
  }

  return (
    <section className="admin-notification-settings" aria-labelledby="admin-notification-title">
      <div className="dashboard-section-header">
        <div>
          <h3 id="admin-notification-title">New order notifications</h3>
          <p>Register administrator devices for background push notifications and review delivery history.</p>
        </div>
        <Button
          type="button"
          variant={enabled ? 'secondary' : 'primary'}
          onClick={() => void toggleNotifications()}
          disabled={busy || (!enabled && !vapidConfigured)}
        >
          {enabled ? <BellOff size={17} /> : <Bell size={17} />}
          {enabled ? 'Pause notifications' : 'Enable notifications'}
        </Button>
      </div>

      {!vapidConfigured && <p className="form-hint">Web Push is not operational until the backend VAPID public/private keys and claims email are configured.</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      {message && <p className="text-success" role="status">{message}</p>}

      <div className="admin-notification-actions">
        <Button type="button" variant="secondary" onClick={() => void registerThisDevice()} disabled={busy || !vapidConfigured}>
          {busy ? <Loader2 size={17} className="animate-spin" /> : <Bell size={17} />}
          Enable New Order Notifications on This Device
        </Button>
        <Button type="button" variant="ghost" onClick={() => void sendTest()} disabled={busy || devices.length === 0}>
          Send test notification
        </Button>
      </div>

      <div className="admin-notification-list">
        <h4>Registered devices</h4>
        {devices.length === 0 ? <p>No administrator devices are registered.</p> : devices.map((device) => (
          <div className="admin-notification-row" key={device.id}>
            <span>
              <strong>{device.device_label}</strong>
              <small>Registered {device.created_at ? new Date(device.created_at).toLocaleString() : 'recently'}</small>
            </span>
            <Button type="button" variant="ghost" size="sm" onClick={() => void removeDevice(device.id)} disabled={busy} aria-label={`Remove ${device.device_label}`}>
              <Trash2 size={16} /> Remove
            </Button>
          </div>
        ))}
      </div>

      <div className="admin-notification-list">
        <div className="dashboard-section-header">
          <h4>Recent notification delivery history</h4>
          <Button type="button" variant="ghost" size="sm" onClick={() => void refresh()} disabled={busy}>
            <RefreshCw size={15} /> Refresh
          </Button>
        </div>
        {deliveries.length === 0 ? <p>No order notification attempts have been recorded.</p> : deliveries.map((delivery) => (
          <div className="admin-notification-row" key={delivery.id}>
            <span>
              <strong>{delivery.channel.toUpperCase()} · {delivery.order_number}</strong>
              <small>{delivery.recipient} · {delivery.created_at ? new Date(delivery.created_at).toLocaleString() : ''}</small>
              {delivery.error_message && <small className="form-error">{delivery.error_message}</small>}
            </span>
            <span className={`notification-status notification-status--${delivery.status}`}>{delivery.status}</span>
            {delivery.status !== 'sent' && (
              <Button type="button" variant="ghost" size="sm" onClick={() => void retryDelivery(delivery.id)} disabled={busy}>
                Retry
              </Button>
            )}
          </div>
        ))}
      </div>
    </section>
  )
}
