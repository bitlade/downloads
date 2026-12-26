# Part of Bitlade Pay for Odoo. See LICENSE file for full copyright and licensing details.

import json
import logging
import time

from odoo import http
from odoo.exceptions import ValidationError
from odoo.http import request

from odoo.addons.payment_bitlade import bitlade_logic as logic

_logger = logging.getLogger(__name__)


class BitladeController(http.Controller):
    _return_url = '/payment/bitlade/return'
    _webhook_url = '/payment/bitlade/webhook'

    @http.route(
        _return_url, type='http', auth='public', methods=['GET', 'POST'], csrf=False,
        save_session=False,
    )
    def bitlade_return_from_checkout(self, **data):
        """ The customer comes back from the Bitlade checkout.

        The invoice is read from the Bitlade API, so the return parameters carry no trust. The
        route is flagged with `save_session=False` like other providers' return routes, so the
        redirect to `/payment/status` finds the customer's session again.

        :param dict data: Only `ref`, the transaction reference put in the return URL.
        """
        reference = data.get('ref')
        if reference:
            try:
                request.env['payment.transaction'].sudo()._handle_notification_data(
                    'bitlade', {'reference': reference}
                )
            except ValidationError:
                _logger.warning("Bitlade: could not update transaction %s on return", reference)
        return request.redirect('/payment/status')

    @http.route(_webhook_url, type='http', auth='public', methods=['POST'], csrf=False)
    def bitlade_webhook(self, **_kwargs):
        """ Receive a signed Bitlade webhook.

        Answers 401 for a bad signature, 503 when Bitlade should retry, 200 otherwise.

        :return: A short JSON answer
        """
        raw = request.httprequest.get_data()
        header = request.httprequest.headers.get('Bitlade-Signature', '')
        now = int(time.time())
        providers = request.env['payment.provider'].sudo().search(
            [('code', '=', 'bitlade'), ('state', '!=', 'disabled')]
        )
        provider = providers.filtered(
            lambda p: logic.verify_signature(raw, header, p.bitlade_webhook_secret, now)
        )[:1]
        if not provider:
            _logger.warning("Bitlade webhook: invalid signature")
            return self._answer(401, 'invalid_signature')
        try:
            event = json.loads(raw)
        except ValueError:
            event = None
        if not isinstance(event, dict) or not event.get('id') or not event.get('type'):
            return self._answer(400, 'bad_payload')
        event_type = str(event['type'])
        # Only invoice status events change an order. Others (refund.*, late_payment, test,
        # settled, future types) are acknowledged.
        if not event_type.startswith('invoice.') or event_type in (
            'invoice.settled', 'invoice.late_payment'
        ):
            return self._answer(200, 'ok')
        data = event.get('data') if isinstance(event.get('data'), dict) else {}
        invoice_id = data.get('id')
        if not invoice_id or bool(event.get('livemode')) != provider._bitlade_is_live():
            return self._answer(200, 'ignored')
        _logger.info("Bitlade webhook %s: %s", event['id'], event_type)
        try:
            request.env['payment.transaction'].sudo()._handle_notification_data(
                'bitlade', {'invoice_id': str(invoice_id), 'provider_id': provider.id}
            )
        except ValidationError as error:
            if getattr(error, 'retryable', False):
                return self._answer(503, 'retry')
            _logger.info("Bitlade webhook %s ignored: %s", event['id'], error)
            return self._answer(200, 'ignored')
        return self._answer(200, 'ok')

    @staticmethod
    def _answer(status, result):
        return request.make_response(
            json.dumps({'result': result}), headers=[('Content-Type', 'application/json')],
            status=status,
        )
