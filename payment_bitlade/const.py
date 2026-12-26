# Part of Bitlade Pay for Odoo. See LICENSE file for full copyright and licensing details.

API_URL = 'https://api.bitlade.com'
MODULE_VERSION = '0.2.1'

# Code of the single payment method this provider offers.
PAYMENT_METHOD_CODE = 'crypto_bitlade'

# Odoo 17 expects a list, Odoo 18 a set: a set works for both (only used with `in`).
DEFAULT_PAYMENT_METHOD_CODES = {PAYMENT_METHOD_CODE}
