# Part of Bitlade Pay for Odoo. See LICENSE file for full copyright and licensing details.

import logging
from urllib.parse import quote

import requests

from odoo import _, fields, models
from odoo.exceptions import ValidationError

from odoo.addons.payment_bitlade import const

_logger = logging.getLogger(__name__)


class BitladeApiError(ValidationError):
    """Bitlade could not be reached or answered with an error."""

    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        self.status = status
        self.code = code

    @property
    def retryable(self):
        """True for network errors and 5xx/429: Bitlade should send the webhook again."""
        return self.status is None or self.status >= 500 or self.status == 429


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(
        selection_add=[('bitlade', "Bitlade")], ondelete={'bitlade': 'set default'}
    )
    bitlade_api_key = fields.Char(
        string="API Key",
        help="Bitlade console, Developers > API keys. A tp_live_ key in Enabled state, a tp_test_"
             " key in Test Mode.",
        required_if_provider='bitlade', groups='base.group_system',
    )
    bitlade_webhook_secret = fields.Char(
        string="Webhook Secret",
        help="Bitlade console, Developers > Webhooks. Webhook URL: <your Odoo>/payment/bitlade/webhook",
        required_if_provider='bitlade', groups='base.group_system',
    )

    #=== BUSINESS METHODS ===#

    def _get_default_payment_method_codes(self):
        """ Override of `payment` to return the default payment method codes. """
        default_codes = super()._get_default_payment_method_codes()
        if self.code != 'bitlade':
            return default_codes
        return const.DEFAULT_PAYMENT_METHOD_CODES

    def _bitlade_is_live(self):
        """ Live keys are used when the provider is Enabled, test keys in Test Mode. """
        self.ensure_one()
        return self.state != 'test'

    def _bitlade_make_request(self, endpoint, data=None, method='GET', idempotency_key=None):
        """ Call the Bitlade API.

        The API key is never logged.

        :param str endpoint: Path such as `/v1/invoices`.
        :param dict data: JSON body, if any.
        :param str method: The HTTP method.
        :param str idempotency_key: Sent as `Idempotency-Key`, if given.
        :return: The decoded JSON answer.
        :rtype: dict
        :raise: BitladeApiError
        """
        self.ensure_one()
        api_key = (self.sudo().bitlade_api_key or '').strip()
        if not api_key:
            raise BitladeApiError("Bitlade: " + _("The API key is missing."), status=400)
        prefix = 'tp_live_' if self._bitlade_is_live() else 'tp_test_'
        if not api_key.startswith(prefix):
            raise BitladeApiError("Bitlade: " + _(
                "The API key must start with %(prefix)s in this provider state.", prefix=prefix
            ), status=400)
        url = const.API_URL + endpoint
        headers = {
            'Authorization': f'Bearer {api_key}',
            'Accept': 'application/json',
            'User-Agent': f'bitlade-odoo/{const.MODULE_VERSION}',
        }
        if idempotency_key:
            headers['Idempotency-Key'] = idempotency_key
        try:
            response = requests.request(method, url, json=data, headers=headers, timeout=25)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            _logger.warning("Unable to reach Bitlade at %s", endpoint)
            raise BitladeApiError("Bitlade: " + _("Could not establish the connection to the API."))
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if not response.ok or not isinstance(payload, dict):
            error = (payload or {}).get('error') if isinstance(payload, dict) else None
            error = error if isinstance(error, dict) else {}
            message = error.get('message') or f"HTTP {response.status_code}"
            _logger.warning("Bitlade API error on %s: HTTP %s %s", endpoint, response.status_code,
                            error.get('code', ''))
            raise BitladeApiError(
                "Bitlade: " + _("The communication with the API failed. Bitlade says: %s", message),
                status=response.status_code, code=error.get('code'),
            )
        return payload

    def _bitlade_get_invoice(self, invoice_id):
        """ Read one invoice from Bitlade (the source of truth for its status). """
        return self._bitlade_make_request(f'/v1/invoices/{quote(str(invoice_id), safe="")}')

    def action_bitlade_test_connection(self):
        """ Check the API key against Bitlade and show the result. """
        self.ensure_one()
        try:
            self._bitlade_make_request('/v1/invoices?limit=1')
        except BitladeApiError as error:
            message, kind = str(error.args[0]), 'danger'
        else:
            message = _("Connected to Bitlade (%s).", _("live") if self._bitlade_is_live() else _("test"))
            kind = 'success'
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': _("Bitlade"), 'message': message, 'type': kind, 'sticky': False},
        }
