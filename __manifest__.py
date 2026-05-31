{
    'name': 'Compound Information System',
    'version': '1.0',
    'category': 'Extra Tools',
    'summary': """""",
    'description': """""",
    'author': 'ِabdelrahman ashraf ',
    'depends': ['base', 'contacts', 'account'],
    'data': [
        'security/ir.model.access.csv',
        'views/inherit_res_partner.xml',
        'views/compound_unit_views.xml',
        'views/unit_collection_importer_views.xml',
        'views/inherit_account_move_views.xml',
        'views/compound_actions.xml',
        'views/menus.xml',

    ],
    # "assets": {
    #     "web.assets_backend": [
    #         '/cis/static/src/js/webhook_rendered.js',
    #     ],
    # },
    'license': 'LGPL-3',
    'installable': True,
    'auto_install': False,
    'application': False,
}
