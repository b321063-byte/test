# """
# app/services/email_service.py
# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Async SMTP helper used for support ticket notifications.

# Environment variables required:
#     SMTP_HOST       e.g. smtp.gmail.com
#     SMTP_PORT       e.g. 587
#     SMTP_USERNAME   sender address / login
#     SMTP_PASSWORD   app-password or SMTP password
#     SMTP_FROM_NAME  display name   (default: "LexQuill Support")

# Optional:
#     SUPPORT_EMAIL   override the destination address
#                     (default: support.lexQuill@aiordinate.com)
# """

# import os
# import logging
# from email.mime.multipart import MIMEMultipart
# from email.mime.text import MIMEText

# import aiosmtplib

# logger = logging.getLogger(__name__)

# SMTP_HOST     = os.getenv("SMTP_HOST", "smtp.gmail.com")
# SMTP_PORT     = int(os.getenv("SMTP_PORT", 587))
# SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
# SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
# SMTP_FROM     = os.getenv("SMTP_USERNAME", "noreply@aiordinate.com")
# SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "LexQuill Support")

# SUPPORT_INBOX = os.getenv("SUPPORT_EMAIL", "support.lexQuill@aiordinate.com")


# def _from_header() -> str:
#     return f"{SMTP_FROM_NAME} <{SMTP_FROM}>"


# async def _send(msg: MIMEMultipart) -> None:
#     """Low-level send — raises on failure so callers can decide to swallow."""
#     await aiosmtplib.send(
#         msg,
#         hostname=SMTP_HOST,
#         port=SMTP_PORT,
#         username=SMTP_USERNAME,
#         password=SMTP_PASSWORD,
#         start_tls=True,
#     )


# # ---------------------------------------------------------------------------
# # Public helpers
# # ---------------------------------------------------------------------------

# async def send_support_notification(
#     *,
#     ticket_id: str,
#     name: str,
#     email: str,
#     subject: str,
#     message: str,
# ) -> None:
#     """
#     Notify the support inbox that a new ticket has been submitted.
#     Swallows SMTP errors so a mail failure never breaks the API response.
#     """
#     msg = MIMEMultipart("alternative")
#     msg["Subject"] = f"[LexQuill Support] {subject}"
#     msg["From"]    = _from_header()
#     msg["To"]      = SUPPORT_INBOX
#     msg["Reply-To"] = email

#     plain = (
#         f"New support ticket — #{ticket_id}\n\n"
#         f"From   : {name} <{email}>\n"
#         f"Subject: {subject}\n\n"
#         f"Message:\n{message}\n"
#     )
#     html = f"""
#     <html><body style="font-family:Arial,sans-serif;color:#1a1a1a;max-width:600px;margin:auto">
#       <div style="border-left:4px solid #000;padding:0 24px;margin:32px 0">
#         <h2 style="font-size:18px;margin-bottom:4px">New Support Ticket #{ticket_id}</h2>
#         <p style="color:#555;margin:0 0 20px">Submitted via LexQuill support form</p>
#         <table style="border-collapse:collapse;width:100%;font-size:14px">
#           <tr><td style="padding:8px 0;color:#888;width:80px">From</td>
#               <td style="padding:8px 0"><strong>{name}</strong> &lt;{email}&gt;</td></tr>
#           <tr><td style="padding:8px 0;color:#888">Subject</td>
#               <td style="padding:8px 0">{subject}</td></tr>
#         </table>
#         <hr style="border:none;border-top:1px solid #eee;margin:20px 0">
#         <p style="font-size:14px;line-height:1.7;white-space:pre-line">{message}</p>
#       </div>
#       <p style="font-size:12px;color:#aaa;text-align:center;margin-top:40px">
#         LexQuill · AIOrdinate Pty Ltd · Melbourne, AU
#       </p>
#     </body></html>
#     """

#     msg.attach(MIMEText(plain, "plain"))
#     msg.attach(MIMEText(html, "html"))

#     try:
#         await _send(msg)
#         logger.info("Support notification sent for ticket %s", ticket_id)
#     except Exception as exc:
#         logger.error("Failed to send support notification for ticket %s: %s", ticket_id, exc)


# async def send_support_acknowledgement(
#     *,
#     name: str,
#     email: str,
#     subject: str,
#     ticket_id: str,
# ) -> None:
#     """
#     Send a thank-you acknowledgement to the user who raised the ticket.
#     Swallows SMTP errors so a mail failure never breaks the API response.
#     """
#     msg = MIMEMultipart("alternative")
#     msg["Subject"] = f"We received your query — LexQuill Support"
#     msg["From"]    = _from_header()
#     msg["To"]      = f"{name} <{email}>"

#     plain = (
#         f"Hi {name},\n\n"
#         f"Thank you for reaching out to LexQuill Support.\n\n"
#         f"We have received your query:\n"
#         f"  Ticket  : #{ticket_id}\n"
#         f"  Subject : {subject}\n\n"
#         f"Our team will review your message and get back to you within "
#         f"2 working days.\n\n"
#         f"If your issue is critical, reply to this email with 'URGENT' in "
#         f"the subject line.\n\n"
#         f"Regards,\n"
#         f"LexQuill Support Team\n"
#         f"support.lexQuill@aiordinate.com\n"
#     )
#     html = f"""
#     <html><body style="font-family:Arial,sans-serif;color:#1a1a1a;max-width:600px;margin:auto;padding:40px 20px">

#       <!-- Header -->
#       <div style="text-align:center;margin-bottom:40px">
#         <h1 style="font-size:28px;font-weight:900;letter-spacing:-0.03em;margin:0">
#           Lex<span style="color:#888">Quill</span>
#         </h1>
#         <p style="color:#aaa;font-size:11px;text-transform:uppercase;letter-spacing:.15em;margin:4px 0 0">
#           Support Center
#         </p>
#       </div>

#       <!-- Card -->
#       <div style="background:#f9f9f9;border:1px solid #eee;border-radius:16px;padding:32px">
#         <p style="margin:0 0 8px;font-size:14px;color:#555">Hi <strong>{name}</strong>,</p>
#         <p style="margin:0 0 24px;font-size:14px;color:#555;line-height:1.6">
#           Thank you for contacting LexQuill Support. We've received your query and
#           our team is on it.
#         </p>

#         <!-- Ticket box -->
#         <div style="background:#fff;border:1px solid #e5e5e5;border-radius:10px;padding:20px;margin-bottom:24px">
#           <p style="margin:0 0 4px;font-size:11px;font-weight:700;text-transform:uppercase;
#                     letter-spacing:.12em;color:#aaa">Your Ticket</p>
#           <p style="margin:0 0 12px;font-size:20px;font-weight:900;color:#000">#{ticket_id}</p>
#           <p style="margin:0;font-size:13px;color:#666">
#             <span style="color:#aaa">Subject:</span>&nbsp; {subject}
#           </p>
#         </div>

#         <!-- Timeline -->
#         <div style="display:flex;align-items:flex-start;gap:14px;margin-bottom:24px">
#           <div style="width:36px;height:36px;background:#000;border-radius:10px;display:flex;
#                       align-items:center;justify-content:center;flex-shrink:0">
#             <span style="color:#fff;font-size:18px">⏱</span>
#           </div>
#           <div>
#             <p style="margin:0;font-size:13px;font-weight:700">Response within 2 working days</p>
#             <p style="margin:4px 0 0;font-size:12px;color:#888">
#               Mon – Fri · 10 AM – 6 PM AEST/AEDT · Melbourne, AU
#             </p>
#           </div>
#         </div>

#         <p style="margin:0;font-size:13px;color:#888;line-height:1.6">
#           Need urgent help? Reply with
#           <strong style="color:#000;font-style:italic">URGENT</strong>
#           in the subject and we'll prioritise your request.
#         </p>
#       </div>

#       <!-- Footer -->
#       <p style="text-align:center;font-size:11px;color:#bbb;margin-top:32px">
#         © 2026 LexQuill · AIOrdinate Pty Ltd · Melbourne, AU<br>
#         <a href="mailto:support.lexQuill@aiordinate.com" style="color:#bbb">
#           support.lexQuill@aiordinate.com
#         </a>
#       </p>
#     </body></html>
#     """

#     msg.attach(MIMEText(plain, "plain"))
#     msg.attach(MIMEText(html, "html"))

#     try:
#         await _send(msg)
#         logger.info("Acknowledgement sent to %s for ticket %s", email, ticket_id)
#     except Exception as exc:
#         logger.error(
#             "Failed to send acknowledgement to %s for ticket %s: %s",
#             email, ticket_id, exc,
#         )






"""
app/services/email_service.py
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Sends email via Azure Communication Services (ACS) Email SDK.

Why ACS over Graph API:
  - Dedicated sending infrastructure — no M365 tenant throttle risk
  - Built-in bounce / delivery event tracking via Azure Event Grid
  - Dedicated SPF + DKIM per verified domain → better deliverability
  - Pay-as-you-go: ~$0.00025/email (negligible at support-ticket volumes)
  - Replies still land in the shared Outlook mailbox via replyTo

Azure setup (one-time):
  1. Create an "Email Communication Services" resource in Azure Portal
  2. Add a domain — either:
       a. Custom domain (aiordinate.com) — add TXT / DKIM / DKIM2 DNS records
       b. Azure-managed domain (free, e.g. abc123.azurecomm.net) for testing
  3. Create an "Azure Communication Services" resource in the same region
  4. Link the email domain: ACS resource → Email → Domains → Connect
  5. Grab the connection string from ACS resource → Keys

Environment variables:
    ACS_CONNECTION_STRING   Full ACS connection string (from Azure Portal → Keys)
    ACS_SENDER_ADDRESS      Verified sender e.g. support@aiordinate.com
                            (must belong to the domain you connected in step 4)
    SUPPORT_INBOX           Where ticket notifications are delivered.
                            Default: same as ACS_SENDER_ADDRESS.
                            Can be your shared mailbox address —
                            replies go there via the replyTo header.

Install:
    pip install azure-communication-email
"""

import os
import logging

from azure.communication.email import EmailClient
from azure.core.exceptions import HttpResponseError

logger = logging.getLogger(__name__)

ACS_CONNECTION_STRING = os.getenv("ACS_CONNECTION_STRING", "")
ACS_SENDER_ADDRESS    = os.getenv("ACS_SENDER_ADDRESS", "")
SUPPORT_INBOX         = os.getenv("SUPPORT_INBOX", ACS_SENDER_ADDRESS)


def _get_client() -> EmailClient:
    if not ACS_CONNECTION_STRING:
        raise RuntimeError(
            "ACS_CONNECTION_STRING is not set. "
            "Copy it from Azure Portal → your ACS resource → Keys."
        )
    return EmailClient.from_connection_string(ACS_CONNECTION_STRING)


def _sender() -> str:
    if not ACS_SENDER_ADDRESS:
        raise RuntimeError(
            "ACS_SENDER_ADDRESS is not set. "
            "Use a verified domain address e.g. support@aiordinate.com."
        )
    return ACS_SENDER_ADDRESS


# ---------------------------------------------------------------------------
# Internal helper
# ---------------------------------------------------------------------------

async def _send(
    *,
    to_address: str,
    to_name: str,
    subject: str,
    html_body: str,
    reply_to_address: str | None = None,
    reply_to_name: str | None = None,
) -> None:
    """
    Send one email via ACS SDK (synchronous SDK, called from async context).
    ACS SDK is synchronous — wrapping in run_in_executor keeps FastAPI non-blocking.
    """
    import asyncio
    from functools import partial

    message: dict = {
        "senderAddress": _sender(),
        "recipients": {
            "to": [{"address": to_address, "displayName": to_name}],
        },
        "content": {
            "subject": subject,
            "html": html_body,
        },
    }

    if reply_to_address:
        message["replyTo"] = [
            {"address": reply_to_address, "displayName": reply_to_name or ""}
        ]

    def _sync_send():
        client = _get_client()
        poller = client.begin_send(message)
        result = poller.result()
        return result

    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _sync_send)


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

async def send_support_notification(
    *,
    ticket_id: str,
    name: str,
    email: str,
    subject: str,
    message: str,
) -> None:
    """
    Notify the support inbox that a new ticket was submitted.
    replyTo is set to the user so the team can hit Reply in Outlook
    and reach them directly without copy-pasting anything.
    Swallows errors — a mail failure must never break the API response.
    """
    html_body = f"""
    <html><body style="font-family:Arial,sans-serif;color:#1a1a1a;max-width:600px;margin:auto">
      <div style="border-left:4px solid #000;padding:0 24px;margin:32px 0">
        <h2 style="font-size:18px;margin-bottom:4px">New Support Ticket #{ticket_id}</h2>
        <p style="color:#555;margin:0 0 20px">Submitted via LexQuill support form</p>
        <table style="border-collapse:collapse;width:100%;font-size:14px">
          <tr>
            <td style="padding:8px 0;color:#888;width:80px">From</td>
            <td style="padding:8px 0"><strong>{name}</strong> &lt;{email}&gt;</td>
          </tr>
          <tr>
            <td style="padding:8px 0;color:#888">Subject</td>
            <td style="padding:8px 0">{subject}</td>
          </tr>
          <tr>
            <td style="padding:8px 0;color:#888">Ticket ID</td>
            <td style="padding:8px 0">#{ticket_id}</td>
          </tr>
        </table>
        <hr style="border:none;border-top:1px solid #eee;margin:20px 0">
        <p style="font-size:14px;line-height:1.7;white-space:pre-line">{message}</p>
      </div>
      <p style="font-size:12px;color:#aaa;text-align:center;margin-top:40px">
        LexQuill · AIOrdinate Pty Ltd · Melbourne, AU
      </p>
    </body></html>
    """

    try:
        await _send(
            to_address       = SUPPORT_INBOX,
            to_name          = "LexQuill Support",
            subject          = f"[LexQuill Support] {subject}",
            html_body        = html_body,
            reply_to_address = email,
            reply_to_name    = name,
        )
        logger.info("Support notification sent for ticket %s", ticket_id)
    except HttpResponseError as exc:
        logger.error(
            "ACS rejected support notification for ticket %s: %s",
            ticket_id, exc,
        )
    except Exception as exc:
        logger.error(
            "Failed to send support notification for ticket %s: %s",
            ticket_id, exc,
        )


async def send_support_acknowledgement(
    *,
    name: str,
    email: str,
    subject: str,
    ticket_id: str,
) -> None:
    """
    Thank-you acknowledgement to the user who raised the ticket.
    Swallows errors — a mail failure must never break the API response.
    """
    html_body = f"""
    <html><body style="font-family:Arial,sans-serif;color:#1a1a1a;max-width:600px;margin:auto;padding:40px 20px">

      <div style="text-align:center;margin-bottom:40px">
        <h1 style="font-size:28px;font-weight:900;letter-spacing:-0.03em;margin:0">
          Lex<span style="color:#888">Quill</span>
        </h1>
        <p style="color:#aaa;font-size:11px;text-transform:uppercase;letter-spacing:.15em;margin:4px 0 0">
          Support Center
        </p>
      </div>

      <div style="background:#f9f9f9;border:1px solid #eee;border-radius:16px;padding:32px">
        <p style="margin:0 0 8px;font-size:14px;color:#555">Hi <strong>{name}</strong>,</p>
        <p style="margin:0 0 24px;font-size:14px;color:#555;line-height:1.6">
          Thank you for contacting LexQuill Support. We've received your query
          and our team is on it.
        </p>

        <div style="background:#fff;border:1px solid #e5e5e5;border-radius:10px;padding:20px;margin-bottom:24px">
          <p style="margin:0 0 4px;font-size:11px;font-weight:700;text-transform:uppercase;
                    letter-spacing:.12em;color:#aaa">Your Ticket</p>
          <p style="margin:0 0 12px;font-size:20px;font-weight:900;color:#000">#{ticket_id}</p>
          <p style="margin:0;font-size:13px;color:#666">
            <span style="color:#aaa">Subject:</span>&nbsp; {subject}
          </p>
        </div>

        <div style="display:flex;align-items:flex-start;gap:14px;margin-bottom:24px">
          <div style="min-width:36px;height:36px;background:#000;border-radius:10px;
                      display:flex;align-items:center;justify-content:center">
            <span style="color:#fff;font-size:18px">&#9201;</span>
          </div>
          <div>
            <p style="margin:0;font-size:13px;font-weight:700">Response within 2 working days</p>
            <p style="margin:4px 0 0;font-size:12px;color:#888">
              Mon – Fri · 10 AM – 6 PM AEST/AEDT · Melbourne, AU
            </p>
          </div>
        </div>

        <p style="margin:0;font-size:13px;color:#888;line-height:1.6">
          Need urgent help? Reply to this email with
          <strong style="color:#000;font-style:italic">URGENT</strong>
          in the subject and we'll prioritise your request.
        </p>
      </div>

      <p style="text-align:center;font-size:11px;color:#bbb;margin-top:32px">
        © 2026 LexQuill · AIOrdinate Pty Ltd · Melbourne, AU<br>
        <a href="mailto:{ACS_SENDER_ADDRESS}" style="color:#bbb">{ACS_SENDER_ADDRESS}</a>
      </p>
    </body></html>
    """

    try:
        await _send(
            to_address = email,
            to_name    = name,
            subject    = "We received your query — LexQuill Support",
            html_body  = html_body,
        )
        logger.info("Acknowledgement sent to %s for ticket %s", email, ticket_id)
    except HttpResponseError as exc:
        logger.error(
            "ACS rejected acknowledgement to %s for ticket %s: %s",
            email, ticket_id, exc,
        )
    except Exception as exc:
        logger.error(
            "Failed to send acknowledgement to %s for ticket %s: %s",
            email, ticket_id, exc,
        )