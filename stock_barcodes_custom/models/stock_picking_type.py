# -*- coding: utf-8 -*-
from odoo import api, fields, models

class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    # SAKLAR AJAIB
    show_in_barcode_dashboard = fields.Boolean(string="Tampilkan di Barcode Dashboard", default=False)
    
    # REFERENSI DATA ASLI DI DATABASE
    barcode_action_window_id = fields.Many2one('ir.actions.act_window', string="Action Ref", copy=False, ondelete="set null")
    barcode_dashboard_button_id = fields.Many2one('stock.barcodes.action', string="Button Ref", copy=False, ondelete="set null")

    def write(self, vals):
        res = super().write(vals)
        if 'show_in_barcode_dashboard' in vals or 'name' in vals:
            for record in self:
                record._sync_barcode_real_records()
        return res

    def _sync_barcode_real_records(self):
        """Membuat DATA ASLI di tabel OCA agar tidak error -13"""
        for rec in self:
            if rec.show_in_barcode_dashboard:
                
                # 1. BIKIN ACTION WINDOW (Jalan Tol ke Kanban)
                if not rec.barcode_action_window_id:
                    view_id = self.env.ref('stock_barcodes_custom.custom_barcode_picking_kanban_view', raise_if_not_found=False)
                    action = self.env['ir.actions.act_window'].create({
                        'name': f'Scan: {rec.name}',
                        'res_model': 'stock.picking',
                        'view_mode': 'kanban,form',
                        'view_id': view_id.id if view_id else False,
                        # FILTER LANGSUNG KERJA (Hanya yg Ready)
                        'domain': f"[('picking_type_id', '=', {rec.id}), ('state', '=', 'assigned')]",
                    })
                    rec.barcode_action_window_id = action.id
                else:
                    rec.barcode_action_window_id.name = f'Scan: {rec.name}'

                # 2. BIKIN DATA ASLI TOMBOL OCA
                if not rec.barcode_dashboard_button_id:
                    button = self.env['stock.barcodes.action'].create({
                        'name': f'SCAN {rec.name}'.upper(),
                        'action_window_id': rec.barcode_action_window_id.id,
                        'icon_class': 'fa-barcode',
                        'active': True, # PAKSA NYALA / AKTIF!
                    })
                    rec.barcode_dashboard_button_id = button.id
                else:
                    # Kalau cuma ganti nama tipe operasi, update tombolnya
                    rec.barcode_dashboard_button_id.name = f'SCAN {rec.name}'.upper()
                    rec.barcode_dashboard_button_id.active = True

            else:
                # BERSIHKAN DATA JIKA SAKLAR DIMATIKAN
                if rec.barcode_dashboard_button_id:
                    rec.barcode_dashboard_button_id.unlink()
                if rec.barcode_action_window_id:
                    rec.barcode_action_window_id.unlink()


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    # FUNGSI BYPASS: Diklik dari Kanban -> Masuk Scanner
    def action_open_barcode_scanner_direct(self):
        """
        FUNGSI BYPASS KANBAN:
        Kita menggunakan fungsi bawaan action_barcode_scan() agar data 
        dipanaskan dengan sempurna persis seperti klik asli!
        """
        self.ensure_one()
        return self.action_barcode_scan()