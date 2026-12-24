"""
Resend Email Service for Pazuri Fish.

Provides email sending functionality using Resend API for wallet recharge notifications.
"""

import logging
import os
from html import escape
from datetime import datetime
from typing import Optional

import requests

logger = logging.getLogger(__name__)


class ResendEmailError(Exception):
    """Raised when Resend email sending fails."""
    pass


class ResendEmailService:
    """
    Resend email service for sending transactional emails.
    """

    API_URL = "https://api.resend.com/emails"

    def __init__(
        self,
        api_key: Optional[str] = None,
        from_email: Optional[str] = None,
        timeout: int = 10,
    ):
        """
        Initialize the Resend email service.

        Args:
            api_key: Resend API key (loads from env if not provided)
            from_email: Sender email address (loads from env if not provided)
            timeout: Request timeout in seconds
        """
        self.api_key = api_key or os.getenv("RESEND_API_KEY")
        self.from_email = from_email or os.getenv("RESEND_FROM_EMAIL", "Pazuri Fish <noreply@pazurifish.com>")
        self.timeout = timeout

        if not self.api_key:
            raise ResendEmailError("RESEND_API_KEY is not configured.")

    def _send(self, to: str, subject: str, html: str, text: Optional[str] = None) -> dict:
        """
        Send an email via Resend API.

        Args:
            to: Recipient email address
            subject: Email subject
            html: HTML email body
            text: Plain text email body (optional)

        Returns:
            Resend API response

        Raises:
            ResendEmailError: If email sending fails
        """
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "from": self.from_email,
            "to": [to],
            "subject": subject,
            "html": html,
        }
        if text:
            payload["text"] = text

        try:
            response = requests.post(
                self.API_URL,
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
            return response.json()
        except requests.HTTPError as exc:
            error_msg = f"Resend API error: {exc.response.status_code} - {exc.response.text}"
            logger.error(error_msg)
            raise ResendEmailError(error_msg) from exc
        except requests.RequestException as exc:
            error_msg = f"Resend request failed: {exc}"
            logger.error(error_msg)
            raise ResendEmailError(error_msg) from exc

    def send_admin_recharge_notification(
        self,
        admin_email: str,
        customer_name: str,
        customer_email: Optional[str],
        customer_phone: str,
        amount: float,
        kopokopo_ref: str,
        mpesa_receipt: Optional[str],
        confirmed_at: datetime,
    ) -> dict:
        """
        Send email to admin when a customer's recharge payment is received.

        Args:
            admin_email: Administrator email address
            customer_name: Customer's full name
            customer_email: Customer's email (optional)
            customer_phone: Customer's phone number
            amount: Recharge amount in KES
            kopokopo_ref: Kopo Kopo transaction reference
            mpesa_receipt: M-Pesa receipt number (optional)
            confirmed_at: Payment confirmation timestamp

        Returns:
            Resend API response
        """
        subject = f"Wallet Recharge Received - {customer_name} - KSh {amount:,.2f}"

        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; color: #333; max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: #1a3c5e; color: white; padding: 20px; border-radius: 8px 8px 0 0; }}
                .content {{ background: #f9fafb; padding: 24px; border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 8px 8px; }}
                .detail-row {{ display: flex; justify-content: space-between; padding: 12px 0; border-bottom: 1px solid #e5e7eb; }}
                .detail-label {{ font-weight: 600; color: #4b5563; }}
                .detail-value {{ color: #1f2937; text-align: right; }}
                .status-badge {{ display: inline-block; background: #fef3c7; color: #92400e; padding: 6px 12px; border-radius: 9999px; font-size: 14px; font-weight: 500; }}
                .footer {{ margin-top: 24px; padding-top: 16px; border-top: 1px solid #e5e7eb; font-size: 13px; color: #6b7280; }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1 style="margin: 0; font-size: 20px;">Wallet Recharge Notification</h1>
            </div>
            <div class="content">
                <p>A customer has completed a wallet recharge payment. The deposit is <strong>awaiting administrator verification</strong>.</p>
                
                <div class="detail-row">
                    <span class="detail-label">Customer Name</span>
                    <span class="detail-value">{customer_name}</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Phone Number</span>
                    <span class="detail-value">{customer_phone}</span>
                </div>
                {f'<div class="detail-row"><span class="detail-label">Email</span><span class="detail-value">{customer_email}</span></div>' if customer_email else ''}
                <div class="detail-row">
                    <span class="detail-label">Recharge Amount</span>
                    <span class="detail-value">KSh {amount:,.2f}</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Kopo Kopo Reference</span>
                    <span class="detail-value">{kopokopo_ref}</span>
                </div>
                {f'<div class="detail-row"><span class="detail-label">M-Pesa Receipt</span><span class="detail-value">{mpesa_receipt}</span></div>' if mpesa_receipt else ''}
                <div class="detail-row">
                    <span class="detail-label">Payment Confirmed</span>
                    <span class="detail-value">{confirmed_at.strftime('%Y-%m-%d %H:%M:%S')}</span>
                </div>
                
                <div style="margin-top: 16px;">
                    <span class="status-badge">Awaiting Admin Verification</span>
                </div>
                
                <p style="margin-top: 16px; font-size: 14px; color: #6b7280;">
                    Please log into the admin dashboard to verify this deposit and credit the customer's wallet.
                </p>
                
                <div class="footer">
                    This is an automated notification from Pazuri Fish. Do not reply to this email.
                </div>
            </div>
        </body>
        </html>
        """

        text = f"""
Wallet Recharge Notification - Awaiting Admin Verification

Customer: {customer_name}
Phone: {customer_phone}
{f'Email: {customer_email}' if customer_email else ''}
Amount: KSh {amount:,.2f}
Kopo Kopo Reference: {kopokopo_ref}
{f'M-Pesa Receipt: {mpesa_receipt}' if mpesa_receipt else ''}
Payment Confirmed: {confirmed_at.strftime('%Y-%m-%d %H:%M:%S')}

Status: Awaiting Admin Verification

Please log into the admin dashboard to verify this deposit and credit the customer's wallet.

---
Pazuri Fish
        """

        return self._send(admin_email, subject, html, text)

    def send_customer_recharge_received(
        self,
        customer_email: str,
        customer_name: str,
        amount: float,
        kopokopo_ref: str,
        mpesa_receipt: Optional[str],
        confirmed_at: datetime,
    ) -> dict:
        """
        Send email to customer confirming payment received and awaiting verification.

        Args:
            customer_email: Customer's email address
            customer_name: Customer's full name
            amount: Recharge amount in KES
            kopokopo_ref: Kopo Kopo transaction reference
            mpesa_receipt: M-Pesa receipt number (optional)
            confirmed_at: Payment confirmation timestamp

        Returns:
            Resend API response
        """
        subject = f"Payment Received - Wallet Recharge of KSh {amount:,.2f}"

        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; color: #333; max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: #1a3c5e; color: white; padding: 20px; border-radius: 8px 8px 0 0; }}
                .content {{ background: #f9fafb; padding: 24px; border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 8px 8px; }}
                .detail-row {{ display: flex; justify-content: space-between; padding: 12px 0; border-bottom: 1px solid #e5e7eb; }}
                .detail-label {{ font-weight: 600; color: #4b5563; }}
                .detail-value {{ color: #1f2937; text-align: right; }}
                .status-badge {{ display: inline-block; background: #fef3c7; color: #92400e; padding: 6px 12px; border-radius: 9999px; font-size: 14px; font-weight: 500; }}
                .footer {{ margin-top: 24px; padding-top: 16px; border-top: 1px solid #e5e7eb; font-size: 13px; color: #6b7280; }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1 style="margin: 0; font-size: 20px;">Payment Received</h1>
            </div>
            <div class="content">
                <p>Hi {customer_name},</p>
                <p>We've received your wallet recharge payment of <strong>KSh {amount:,.2f}</strong>. Your payment is now <strong>awaiting administrator verification</strong> before the funds are added to your wallet balance.</p>
                
                <div class="detail-row">
                    <span class="detail-label">Amount</span>
                    <span class="detail-value">KSh {amount:,.2f}</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Transaction Reference</span>
                    <span class="detail-value">{kopokopo_ref}</span>
                </div>
                {f'<div class="detail-row"><span class="detail-label">M-Pesa Receipt</span><span class="detail-value">{mpesa_receipt}</span></div>' if mpesa_receipt else ''}
                <div class="detail-row">
                    <span class="detail-label">Payment Date</span>
                    <span class="detail-value">{confirmed_at.strftime('%Y-%m-%d %H:%M:%S')}</span>
                </div>
                
                <div style="margin-top: 16px;">
                    <span class="status-badge">Awaiting Verification</span>
                </div>
                
                <p style="margin-top: 16px; font-size: 14px; color: #6b7280;">
                    Once our team verifies the payment, your wallet will be credited and you'll receive a confirmation email. The funds will then be available for immediate use at checkout.
                </p>
                
                <div class="footer">
                    This is an automated notification from Pazuri Fish. If you have questions, please contact our support team.
                </div>
            </div>
        </body>
        </html>
        """

        text = f"""
Payment Received - Wallet Recharge

Hi {customer_name},

We've received your wallet recharge payment of KSh {amount:,.2f}. Your payment is now awaiting administrator verification before the funds are added to your wallet balance.

Amount: KSh {amount:,.2f}
Transaction Reference: {kopokopo_ref}
{f'M-Pesa Receipt: {mpesa_receipt}' if mpesa_receipt else ''}
Payment Date: {confirmed_at.strftime('%Y-%m-%d %H:%M:%S')}

Status: Awaiting Verification

Once our team verifies the payment, your wallet will be credited and you'll receive a confirmation email. The funds will then be available for immediate use at checkout.

---
Pazuri Fish
        """

        return self._send(customer_email, subject, html, text)

    def send_customer_wallet_credited(
        self,
        customer_email: str,
        customer_name: str,
        amount: float,
        new_balance: float,
        transaction_ref: str,
        verified_at: datetime,
    ) -> dict:
        """
        Send email to customer confirming wallet has been credited.

        Args:
            customer_email: Customer's email address
            customer_name: Customer's full name
            amount: Amount credited in KES
            new_balance: Updated wallet balance in KES
            transaction_ref: Transaction reference
            verified_at: Verification timestamp

        Returns:
            Resend API response
        """
        subject = f"Wallet Credited - KSh {amount:,.2f} Added to Your Account"

        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; color: #333; max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: #059669; color: white; padding: 20px; border-radius: 8px 8px 0 0; }}
                .content {{ background: #f9fafb; padding: 24px; border: 1px solid #e5e7eb; border-top: none; border-radius: 0 0 8px 8px; }}
                .detail-row {{ display: flex; justify-content: space-between; padding: 12px 0; border-bottom: 1px solid #e5e7eb; }}
                .detail-label {{ font-weight: 600; color: #4b5563; }}
                .detail-value {{ color: #1f2937; text-align: right; }}
                .balance-box {{ background: #ecfdf5; border: 1px solid #a7f3d0; border-radius: 8px; padding: 16px; margin: 16px 0; text-align: center; }}
                .balance-label {{ font-size: 14px; color: #065f46; margin-bottom: 4px; }}
                .balance-amount {{ font-size: 28px; font-weight: 700; color: #059669; }}
                .status-badge {{ display: inline-block; background: #d1fae5; color: #065f46; padding: 6px 12px; border-radius: 9999px; font-size: 14px; font-weight: 500; }}
                .footer {{ margin-top: 24px; padding-top: 16px; border-top: 1px solid #e5e7eb; font-size: 13px; color: #6b7280; }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1 style="margin: 0; font-size: 20px;">Wallet Credited Successfully</h1>
            </div>
            <div class="content">
                <p>Hi {customer_name},</p>
                <p>Your wallet has been credited with <strong>KSh {amount:,.2f}</strong>. The funds are now available for immediate use.</p>
                
                <div class="balance-box">
                    <div class="balance-label">Available Wallet Balance</div>
                    <div class="balance-amount">KSh {new_balance:,.2f}</div>
                </div>
                
                <div class="detail-row">
                    <span class="detail-label">Amount Credited</span>
                    <span class="detail-value">KSh {amount:,.2f}</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Transaction Reference</span>
                    <span class="detail-value">{transaction_ref}</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Verified On</span>
                    <span class="detail-value">{verified_at.strftime('%Y-%m-%d %H:%M:%S')}</span>
                </div>
                
                <div style="margin-top: 16px;">
                    <span class="status-badge">Available for Spending</span>
                </div>
                
                <p style="margin-top: 16px; font-size: 14px; color: #6b7280;">
                    You can now use your wallet balance for fast checkout on your next order.
                </p>
                
                <div class="footer">
                    This is an automated notification from Pazuri Fish. If you have questions, please contact our support team.
                </div>
            </div>
        </body>
        </html>
        """

        text = f"""
Wallet Credited Successfully

Hi {customer_name},

Your wallet has been credited with KSh {amount:,.2f}. The funds are now available for immediate use.

Available Wallet Balance: KSh {new_balance:,.2f}
Amount Credited: KSh {amount:,.2f}
Transaction Reference: {transaction_ref}
Verified On: {verified_at.strftime('%Y-%m-%d %H:%M:%S')}

Status: Available for Spending

You can now use your wallet balance for fast checkout on your next order.

---
Pazuri Fish
        """

        return self._send(customer_email, subject, html, text)

    def send_customer_pin_recovery(
        self,
        customer_email: str,
        customer_name: str,
        recovery_code: str,
        expires_at: datetime,
    ) -> dict:
        first_name = escape((customer_name or '').strip().split(' ', 1)[0] or 'there')
        safe_code = escape(recovery_code)
        expiry_text = expires_at.strftime('%Y-%m-%d %H:%M UTC')
        subject = 'Your Pazuri Fish PIN recovery code'
        html = f"""<!doctype html>
<html lang="en">
  <body style="margin:0;background:#f4f6f8;font-family:Arial,sans-serif;color:#1f2937">
    <div style="max-width:560px;margin:32px auto;padding:24px;background:#fff;border:1px solid #e5e7eb;border-radius:12px">
      <div style="padding-bottom:16px;border-bottom:1px solid #e5e7eb;color:#c75b12;font-size:20px;font-weight:700">Pazuri Fish</div>
      <h1 style="font-size:21px;margin:24px 0 12px">PIN recovery</h1>
      <p>Hello {first_name},</p>
      <p>An administrator initiated a PIN recovery request for your Pazuri Fish account. Use this temporary code to reset your PIN:</p>
      <p style="margin:24px 0;padding:16px;background:#fff7ed;border:1px solid #fed7aa;border-radius:8px;text-align:center;font-size:28px;font-weight:700;letter-spacing:8px">{safe_code}</p>
      <p>This code expires at <strong>{expiry_text}</strong> and can only be used once. Never share it with anyone, including Pazuri Fish staff.</p>
      <p>If you did not request this, do not use the code. Contact Pazuri Fish support and request another code only when needed.</p>
      <p style="margin-top:28px;color:#6b7280;font-size:13px">Pazuri Fish · Account security</p>
    </div>
  </body>
</html>"""
        text = (
            f"Hello {customer_name or 'there'},\n\n"
            "An administrator initiated a PIN recovery request for your Pazuri Fish account.\n"
            f"Temporary recovery code: {recovery_code}\n"
            f"Expires: {expiry_text}\n\n"
            "The code can be used once. Never share it with anyone, including Pazuri Fish staff. "
            "If you did not request this, do not use it and contact support.\n\nPazuri Fish"
        )
        result = self._send(customer_email, subject, html, text)
        if not result.get('id'):
            raise ResendEmailError('Resend did not return an accepted message ID.')
        return result

    def send_customer_email_verification(
        self,
        customer_email: str,
        customer_name: str,
        verification_code: str,
        expires_at: datetime,
    ) -> dict:
        first_name = escape((customer_name or '').strip().split(' ', 1)[0] or 'there')
        safe_code = escape(verification_code)
        expiry_text = expires_at.strftime('%Y-%m-%d %H:%M UTC')
        subject = 'Verify your Pazuri Fish email address'
        html = f"""<!doctype html>
<html lang="en">
  <body style="margin:0;background:#f4f6f8;font-family:Arial,sans-serif;color:#1f2937">
    <div style="max-width:560px;margin:32px auto;padding:24px;background:#fff;border:1px solid #e5e7eb;border-radius:12px">
      <div style="padding-bottom:16px;border-bottom:1px solid #e5e7eb;color:#c75b12;font-size:20px;font-weight:700">Pazuri Fish</div>
      <h1 style="font-size:21px;margin:24px 0 12px">Verify your email</h1>
      <p>Hello {first_name},</p>
      <p>Enter this one-time code to verify the email address registered to your Pazuri Fish account:</p>
      <p style="margin:24px 0;padding:16px;background:#fff7ed;border:1px solid #fed7aa;border-radius:8px;text-align:center;font-size:28px;font-weight:700;letter-spacing:8px">{safe_code}</p>
      <p>This code expires at <strong>{expiry_text}</strong>. Do not share it with anyone.</p>
      <p>If you did not request verification, you can ignore this message.</p>
      <p style="margin-top:28px;color:#6b7280;font-size:13px">Pazuri Fish · Account security</p>
    </div>
  </body>
</html>"""
        text = (
            f"Hello {customer_name or 'there'},\n\n"
            "Use this one-time code to verify the email address registered to your Pazuri Fish account:\n"
            f"{verification_code}\nExpires: {expiry_text}\n\n"
            "Do not share this code with anyone. If you did not request verification, ignore this message.\n\nPazuri Fish"
        )
        result = self._send(customer_email, subject, html, text)
        if not result.get('id'):
            raise ResendEmailError('Resend did not return an accepted message ID.')
        return result


# Global service instance
_resend_service: Optional[ResendEmailService] = None


def get_resend_service() -> ResendEmailService:
    """Get the global Resend email service instance (singleton)."""
    global _resend_service
    if _resend_service is None:
        _resend_service = ResendEmailService()
    return _resend_service


def reset_resend_service() -> None:
    """Reset the global service instance (for testing)."""
    global _resend_service
    _resend_service = None