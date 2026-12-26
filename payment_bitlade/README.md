# Bitlade for Odoo

Accept USDT, USDC, BTC, ETH, SOL and LTC on 8 networks (BTC, LTC, SOL, ETH, BNB Chain, Base, Arbitrum, Polygon) in Odoo eCommerce, invoices and sales orders. Non-custodial: the money goes straight to your wallet. One flat fee of 0.8% per payment (minimum fee $0.25, details at https://bitlade.com/pricing). Minimum payment $1 ($10 on BTC and ETH). No KYC to start.

Works with Odoo 17.0 and 18.0 (Community and Enterprise). Version 0.2.1.

## Install

1. Copy the folder `payment_bitlade` into your Odoo addons path and restart Odoo. Or unzip the release zip there.
2. Apps > Update Apps List, search "Bitlade", Activate.
3. Accounting (or Website) > Configuration > Payment Providers > **Bitlade**.
4. Paste the **API key** and the **Webhook secret**, set the state to **Test Mode** with a `tp_test_` key, or **Enabled** with a `tp_live_` key, and click **Test connection**.
5. In the Bitlade console, Developers > Webhooks, add `https://YOUR-ODOO/payment/bitlade/webhook` and copy its secret into the provider.

Keys are visible to administrators only. Odoo stores the amount in the currency of the order; Bitlade converts it at checkout and locks the price for 15 minutes.

## How orders move

| Bitlade invoice | Odoo transaction |
|---|---|
| pending, confirming | Pending |
| paid, overpaid | Done. For an overpayment a refund case opens and the merchant decides |
| underpaid | Error: held for review in the Bitlade console |
| expired, canceled | Canceled. The customer can pay again |

`paid` already includes small underpayments you allowed in the Bitlade console (up to 5%). Every webhook is checked for a valid `Bitlade-Signature` (5 minute window) and then the invoice is read again from the Bitlade API with your key: its status, currency and amount decide, not the webhook body. Test and live never mix. A duplicate or out-of-order webhook cannot pay an order twice or reopen a finished one.

If a customer pays too much or too late, a refund case opens in the Bitlade console and the merchant decides. This is handled in Bitlade, not in Odoo.

## Uninstall

Apps > Bitlade > Uninstall. The provider and its payment method are removed. If transactions still use the provider, it is kept but switched off and its code reset. Keys are not kept.

## Tests

`python3 tests/test_bitlade.py` runs the logic and the Odoo model and controller code against a mocked Bitlade API. The `tests/` folder is not needed on a server.

License: LGPL-3. Support: support@bitlade.com, https://bitlade.com
