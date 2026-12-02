{
    'name': 'EventDesigner',
    'version': '20.0.1.1.0',
    'category': 'Productivity',
    'summary': "Créez le plan de salle d'un événement et placez vos invités visuellement",
    'description': """
EventDesigner
=============
Choisissez un type d'événement (mariage, conférence, réunion, concert ou libre),
la forme de la salle (rectangle, L, U, T), puis composez le plan : tables, rangées
de chaises, zones debout, scène, buffet, bar, porte... Déplacez tout à la souris,
affectez les invités, et laissez le module détecter les problèmes de capacité.
La répartition automatique suit les règles que vous choisissez.
    """,
    'author': 'EventDesigner',
    'license': 'LGPL-3',
    'depends': ['base', 'web'],
    'data': [
        'security/security.xml',
        'security/ir.access.csv',
        'views/group_views.xml',
        'views/event_type_views.xml',
        'views/room_views.xml',
        'views/table_views.xml',
        'views/guest_views.xml',
        'views/event_views.xml',
        'views/wizard_views.xml',
        'data/data.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'event_designer/static/src/css/plan.css',
            'event_designer/static/src/js/plan.js',
            'event_designer/static/src/xml/plan.xml',
        ],
    },
    'application': True,
    'installable': True,
}
