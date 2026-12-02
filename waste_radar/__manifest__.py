{
    'name': 'WasteRadar',
    'version': '20.0.1.0.0',
    'category': 'Inventory/Inventory',
    'summary': 'Déclaration des pertes, validation, actions correctives et détection du stock dormant',
    'description': """
WasteRadar aide les entreprises à surveiller les pertes de stock et à éviter le gaspillage :
déclaration des pertes, validation par les responsables, actions correctives,
détection du stock dormant et estimation de sa valeur financière.
    """,
    'author': 'WasteRadar',
    'license': 'LGPL-3',
    'depends': ['stock', 'stock_account', 'mail', 'hr'],
    'data': [
        'security/security.xml',
        'security/ir.access.csv',
        'data/data.xml',
        'views/waste_reason_views.xml',
        'views/waste_report_views.xml',
        'views/waste_action_views.xml',
        'views/waste_dormant_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
    ],
    'application': True,
    'installable': True,
}
