{
    'name': 'Stock Barcodes Custom Matahari',
    'depends': ['stock_barcodes'], # Ini kunci biar dia load SETELAH oca selesai
    'data': [
        'views/stock_barcodes_option_group_views.xml',
                'views/stock_picking_custom_views.xml',
    ],

    'installable': True,
}