# Part of Bitlade Pay for Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Payment Provider: Bitlade',
    'version': '18.0.0.2.1',
    'category': 'Accounting/Payment Providers',
    'sequence': 360,
    'summary': "Accept USDT, USDC, BTC, ETH, SOL and LTC on 8 networks. Non-custodial, 0.8% flat fee.",
    'description': " ",  # Non-empty string to avoid loading the README file.
    'author': 'Bitlade',
    'website': 'https://bitlade.com',
    'support': 'support@bitlade.com',
    'depends': ['payment'],
    'data': [
        'views/payment_bitlade_templates.xml',
        'views/payment_provider_views.xml',

        'data/payment_method_data.xml',
        'data/payment_provider_data.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'images': ['static/description/banner.png'],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
