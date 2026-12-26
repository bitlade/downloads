# Part of Bitlade Pay for Odoo. See LICENSE file for full copyright and licensing details.

import logging
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse

from odoo import _, models
from odoo.exceptions import ValidationError

from odoo.addons.payment_bitlade import bitlade_logic as logic
from odoo.addons.payment_bitlade.controllers.main import BitladeController

_logger = logging.getLogger(__name__)


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    def _get_specific_rendering_values(self, processing_values):
        """ Override of `payment` to create the Bitlade invoice and return its checkout URL.

        Note: self.ensure_one() from `_get_processing_values`

        :param dict processing_values: The generic and specific processing values of the transaction
        :return: The dict of provider-specific rendering values
        :rtype: dict
        """
        res = super()._get_specific_rendering_values(processing_values)
        if self.provider_code != 'bitlade':
            return res

        base_url = self.provider_id.get_base_url()
        return_url = urljoin(base_url, BitladeController._return_url) + '?' + urlencode(
            {'ref': self.reference}
        )
        payload = logic.build_invoice_payload(
            amount=self.amount,
            decimal_places=self.currency_id.decimal_places,
            currency=self.currency_id.name,
            reference=self.reference,
            return_url=return_url,
            email=self.partner_id.email or None,
        )
        invoice = self.provider_id._bitlade_make_request(
            '/v1/invoices', data=payload, method='POST',
            idempotency_key=logic.idempotency_key(self.reference),
        )
        if bool(invoice.get('livemode')) != self.provider_id._bitlade_is_live() or not (
            invoice.get('id') and invoice.get('checkout_url')
        ):
            raise ValidationError("Bitlade: " + _("Unexpected answer from the API."))
        # Set now, so the status can be read after the redirection and in webhooks.
        self.provider_reference = invoice['id']
        # Query parameters are passed separately so the redirect form does not strip them.
        checkout_url = invoice['checkout_url']
        return {
            'api_url': checkout_url,
            'url_params': dict(parse_qsl(urlparse(checkout_url).query)),
        }

    def _get_tx_from_notification_data(self, provider_code, notification_data):
        """ Override of `payment` to find the transaction from Bitlade notification data.

        :param str provider_code: The code of the provider that handled the transaction
        :param dict notification_data: `reference` (from the return URL) or `invoice_id` (webhook),
                                       and optionally `provider_id`
        :return: The transaction if found
        :rtype: recordset of `payment.transaction`
        :raise: ValidationError if the data match no transaction
        """
        tx = super()._get_tx_from_notification_data(provider_code, notification_data)
        if provider_code != 'bitlade' or len(tx) == 1:
            return tx

        domain = [('provider_code', '=', 'bitlade')]
        if notification_data.get('provider_id'):
            domain.append(('provider_id', '=', notification_data['provider_id']))
        if notification_data.get('invoice_id'):
            domain.append(('provider_reference', '=', notification_data['invoice_id']))
        elif notification_data.get('reference'):
            domain.append(('reference', '=', notification_data['reference']))
        else:
            raise ValidationError("Bitlade: " + _("Received data with missing reference."))
        tx = self.search(domain, limit=2)
        if len(tx) != 1:
            raise ValidationError("Bitlade: " + _("No transaction found matching the notification."))
        return tx

    def _process_notification_data(self, notification_data):
        """ Override of `payment` to update the transaction from the Bitlade invoice.

        The notification itself is never trusted: the invoice is read again from the API with the
        provider's key and only that answer decides. Repeated notifications are harmless because a
        transaction never leaves a final state.

        Note: self.ensure_one()

        :param dict notification_data: See `_get_tx_from_notification_data`
        :return: None
        """
        super()._process_notification_data(notification_data)
        if self.provider_code != 'bitlade':
            return
        if not self.provider_reference:
            _logger.info("Bitlade: transaction %s has no invoice yet, nothing to update", self.reference)
            return

        invoice = self.provider_id._bitlade_get_invoice(self.provider_reference)
        decision, message = logic.decide(
            invoice,
            expected_id=self.provider_reference,
            expected_currency=self.currency_id.name,
            expected_amount=self.amount,
            decimal_places=self.currency_id.decimal_places,
            livemode=self.provider_id._bitlade_is_live(),
        )
        _logger.info(
            "Bitlade: transaction %s, invoice status %s -> %s", self.reference,
            invoice.get('status') if isinstance(invoice, dict) else None, decision,
        )
        if decision == logic.DONE:
            self._set_done("Bitlade: " + message)
        elif decision == logic.PENDING:
            self._set_pending("Bitlade: " + message)
        elif decision == logic.CANCEL:
            self._set_canceled("Bitlade: " + message)
        elif decision == logic.HOLD:
            _logger.warning("Bitlade: REVIEW transaction %s: %s", self.reference, message)
            self._set_error("Bitlade: " + message)
        else:
            _logger.info("Bitlade: transaction %s ignored: %s", self.reference, message)
