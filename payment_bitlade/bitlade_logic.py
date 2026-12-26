# Part of Bitlade Pay for Odoo. See LICENSE file for full copyright and licensing details.
"""Framework-free Bitlade logic: signature check, request body, status decisions.

Nothing here imports Odoo, so it can be unit tested on its own.
"""

import hashlib
import hmac
import re
from decimal import Decimal, InvalidOperation

SIGNATURE_TOLERANCE = 300  # seconds, as documented for the Bitlade-Signature header

# Decisions returned by `decide`.
DONE = 'done'
PENDING = 'pending'
CANCEL = 'cancel'
HOLD = 'hold'      # money problem: underpaid, or amount/currency do not match
IGNORE = 'ignore'  # nothing to do (mixed live/test, unknown invoice, unknown status)


def verify_signature(raw, header, secret, now, tolerance=SIGNATURE_TOLERANCE):
    """Check `Bitlade-Signature: t=<unix>,v1=<hex>[,v1=<hex>]`.

    v1 = hex(HMAC_SHA256(secret, t + "." + raw_body)). Several v1 values can be present while
    the secret is being rotated; one match is enough.

    :param bytes raw: the raw request body
    :param str header: the header value
    :param str secret: the webhook secret
    :param int now: current unix time
    :rtype: bool
    """
    if not secret or not header:
        return False
    if isinstance(raw, str):
        raw = raw.encode()
    timestamp = ''
    signatures = []
    for part in header.split(','):
        key, sep, value = part.strip().partition('=')
        if not sep:
            continue
        if key == 't':
            timestamp = value
        elif key == 'v1':
            signatures.append(value.lower())
    if not re.fullmatch(r'[0-9]{1,12}', timestamp) or not signatures:
        return False
    if abs(int(now) - int(timestamp)) > tolerance:
        return False
    expected = hmac.new(
        secret.encode(), timestamp.encode() + b'.' + raw, hashlib.sha256
    ).hexdigest()
    ok = False
    for signature in signatures:
        ok = hmac.compare_digest(expected, signature) or ok
    return ok


def format_amount(amount, decimal_places):
    """Decimal string with exactly `decimal_places` decimals, e.g. '49.90'."""
    return f"{Decimal(str(amount)):.{int(decimal_places)}f}"


def build_invoice_payload(*, amount, decimal_places, currency, reference, return_url, email=None):
    """Body for POST /v1/invoices."""
    payload = {
        'amount': format_amount(amount, decimal_places),
        'currency': currency.upper(),
        'order_id': reference,
        'description': reference,
        'redirect_url': return_url,
        'cancel_url': return_url,
        'metadata': {'source': 'odoo', 'odoo_reference': reference},
    }
    if email:
        payload['customer_email'] = email
    return payload


def idempotency_key(reference):
    """One Bitlade invoice per Odoo transaction, even if the request is retried."""
    return f'odoo-{reference}'[:200]


def amounts_match(invoice_amount, tx_amount, decimal_places):
    """True if the Bitlade invoice amount equals the Odoo transaction amount."""
    try:
        quant = Decimal(1).scaleb(-int(decimal_places))
        return (
            Decimal(str(invoice_amount)).quantize(quant) == Decimal(str(tx_amount)).quantize(quant)
        )
    except (InvalidOperation, ValueError, TypeError):
        return False


def decide(invoice, *, expected_id, expected_currency, expected_amount, decimal_places, livemode):
    """Map the Bitlade invoice (as read from the API) to an action on the Odoo transaction.

    Statuses (see docs/api.md): pending, confirming, paid, underpaid, overpaid, expired, canceled.
    `paid` already includes small underpayments the merchant chose to accept in the console
    (up to 5%), so no tolerance is applied here. `overpaid` is a full payment: Bitlade refunds
    the extra to the customer.

    :return: (decision, message)
    """
    if not isinstance(invoice, dict) or str(invoice.get('id') or '') != str(expected_id):
        return IGNORE, "invoice id does not match the transaction"
    if bool(invoice.get('livemode')) != bool(livemode):
        return IGNORE, "live/test mode does not match the provider state"
    status = str(invoice.get('status') or '')
    if status in ('paid', 'overpaid'):
        if invoice.get('verification_pending'):
            return PENDING, "payment confirmed, waiting for the second blockchain check"
        if str(invoice.get('currency') or '').upper() != str(expected_currency).upper():
            return HOLD, "currency mismatch: invoice is in %s, order is in %s" % (
                invoice.get('currency'), expected_currency)
        if not amounts_match(invoice.get('amount'), expected_amount, decimal_places):
            return HOLD, "amount mismatch: invoice is %s, order is %s" % (
                invoice.get('amount'), expected_amount)
        if status == 'overpaid':
            return DONE, "paid (overpaid, Bitlade refunds the extra to the customer)"
        return DONE, "paid"
    if status in ('pending', 'confirming'):
        return PENDING, "waiting for payment" if status == 'pending' else "payment detected, waiting for confirmations"
    if status == 'underpaid':
        return HOLD, "underpaid: only part of the amount arrived. Review it in the Bitlade console"
    if status in ('expired', 'canceled'):
        return CANCEL, "invoice %s without full payment" % status
    return IGNORE, "unknown invoice status %r" % status
