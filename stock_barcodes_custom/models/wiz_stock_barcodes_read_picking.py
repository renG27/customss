from odoo import models, api, _
from odoo.tools.float_utils import float_compare, float_round


class WizStockBarcodesReadPicking(models.TransientModel):
    _inherit = 'wiz.stock.barcodes.read.picking'

    @api.model
    def process_barcode(self, barcode):
        # [MATAHARI INTERCEPTOR] 
        # Jika fungsi ini dipanggil dari Main Menu (Recordset Kosong / not self)
        if not self:
            picking = self.env['stock.picking']
            barcode_clean = barcode.strip()

            # ==========================================
            # 1. CEK SURAT JALAN LANGSUNG (Prefix: WH/)
            # ==========================================
            if barcode_clean.startswith('WH/'):
                picking = self.env['stock.picking'].search([
                    ('name', '=', barcode_clean),
                    ('state', 'not in', ['draft', 'cancel', 'done'])
                ], order='id asc', limit=1)

            # ==========================================
            # 2. CEK PURCHASE ORDER (Prefix: PO- atau P00)
            # ==========================================
            elif barcode_clean.startswith('PO-') or barcode_clean.startswith('P0'):
                # Bersihkan prefix jika pakai Barcode Ticket 'PO-'
                origin_name = barcode_clean.replace('PO-', '') if barcode_clean.startswith('PO-') else barcode_clean
                
                # MATAHARI FIX: Cari objek PO-nya langsung (Pasti Ketemu)
                po = self.env['purchase.order'].search([('name', '=', origin_name)], limit=1)
                if po:
                    # Ambil semua anak Surat Jalan (Picking) milik PO ini yang statusnya siap
                    valid_pickings = po.picking_ids.filtered(
                        lambda p: p.state not in ['draft', 'cancel', 'done'] and p.picking_type_code == 'incoming'
                    )
                    if valid_pickings:
                        # Urutkan berdasarkan jadwal (jika ada backorder), ambil yang paling duluan
                        picking = valid_pickings.sorted(key=lambda p: p.scheduled_date)[0]

            # ==========================================
            # 3. CEK SALES ORDER (Prefix: SO- atau S00)
            # ==========================================
            elif barcode_clean.startswith('SO-') or barcode_clean.startswith('S0'):
                origin_name = barcode_clean.replace('SO-', '') if barcode_clean.startswith('SO-') else barcode_clean
                
                # MATAHARI FIX: Cari objek SO-nya langsung
                so = self.env['sale.order'].search([('name', '=', origin_name)], limit=1)
                if so:
                    valid_pickings = so.picking_ids.filtered(
                        lambda p: p.state not in ['draft', 'cancel', 'done'] and p.picking_type_code == 'outgoing'
                    )
                    if valid_pickings:
                        picking = valid_pickings.sorted(key=lambda p: p.scheduled_date)[0]

            # ==========================================
            # EKSEKUSI: BUKA WIZARD ATAU TOLAK!
            # ==========================================
            if picking:
                # MATAHARI FIX: Eksekusi tombol asli bawaan Odoo agar data dipanaskan dengan sempurna!
                action = picking.action_barcode_scan()
                
                # 1. JALUR NORMAL (Kirim via Bus WebSocket untuk server yang sehat)
                self.env["bus.bus"]._sendone(
                    "stock_barcodes_main_menu",
                    "actions_main_menu_barcode",
                    {
                        "action_ok": True,
                        "action": action,
                        "barcode": barcode_clean,
                    },
                )
                
                # 2. JALUR DARURAT / FALLBACK (Balas via HTTP Response langsung)
                return action
                
            else:
                # JIKA DOKUMEN TIDAK KETEMU / BELUM READY / SUDAH DONE
                pesan_error = f"Dokumen untuk '{barcode_clean}' tidak ditemukan, belum di-Confirm, atau sudah Selesai (Done)!"
                
                # 1. Jalur Normal (Kirim instruksi gagal ke Bus)
                self.env["bus.bus"]._sendone(
                    "stock_barcodes_main_menu",
                    "actions_main_menu_barcode",
                    {
                        "action_ok": False,
                        "barcode": barcode_clean,
                    },
                )
                
                # 2. Jalur Darurat (Lempar notifikasi merah langsung ke layar browser Seuic)
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': 'Scan Ditolak!',
                        'message': pesan_error,
                        'type': 'danger',
                        'sticky': False,
                    }
                }
            
        # Jika bukan format dokumen (misal itu scan Produk/Lot biasa), biarkan OCA yang urus
        return super().process_barcode(barcode)
    
    # ── Fix 1: Ignore Lot Validation ────────────────────────────────────────
    
    def _option_required_hook(self, option_required):
        """OCA menyediakan hook _option_required_hook di wiz.stock.barcodes.read
        untuk skip validasi required field tertentu secara selektif.

        Kalau ignore_lot_validation aktif di option group → lot_id tidak
        diwajibkan meskipun produk pakai lot/serial tracking.
        """
        if (
            option_required.field_name == 'lot_id'
            and getattr(self.option_group_id, 'ignore_lot_validation', False)
        ):
            return True
        return super()._option_required_hook(option_required)

    # ── Fix 2: Safe Rounding ─────────────────────────────────────────────────

    def _safe_rounding(self):
        """Return precision_rounding yang valid (> 0) untuk float_compare.

        Root cause: di onchange environment, self.product_id.uom_id adalah
        relational field yang belum tentu ter-fetch → .rounding = 0.0 → crash.

        Solusi: pakai self.product_uom_id (field wizard) yang di-set eksplisit
        oleh action_product_scaned_post() saat produk di-scan.
        Fallback ke 0.01 kalau product_uom_id juga kosong.
        """
        r = self.product_uom_id.rounding if self.product_uom_id else 0.0
        return r if r > 0 else 0.01

    def check_done_conditions(self):
        """Tangkap AssertionError dari float_compare saat uom_id.rounding = 0.0,
        lalu jalankan ulang dengan _safe_rounding().
        """
        try:
            return super().check_done_conditions()
        except AssertionError as e:
            if 'precision_rounding must be positive' not in str(e):
                raise

            if not self.check_location_contidion():
                return False
            if not self.product_id:
                self._set_messagge_info('info', _('Waiting product'))
                return False
            if not self.check_lot_contidion():
                return False
            if (
                not self.product_qty
                and self._name != 'wiz.stock.barcodes.read.inventory'
            ):
                self._set_messagge_info('info', _('Waiting quantities'))
                return False
            if (
                self.option_group_id.barcode_guided_mode == 'guided'
                and not self._check_guided_values()
            ):
                return False
            if self.manual_entry:
                self._set_messagge_info('success', _('Manual entry OK'))

            rounding = self._safe_rounding()
            if (
                self.picking_type_code != 'incoming'
                and float_compare(
                    self.product_qty,
                    self.qty_available,
                    precision_rounding=rounding,
                ) > 0
                and not self.env.context.get('force_create_move', False)
                and not self.option_group_id.allow_negative_quant
            ):
                self._set_messagge_info(
                    'more_match', _('Quantities not available in location')
                )
                if self.option_group_id.allow_negative_quant:
                    self.visible_force_done = True
                self._set_focus_on_qty_input('product_qty')
                return False

            if self.picking_mode == 'picking_batch':
                return True
            if not self.picking_id:
                if not self._search_candidate_picking():
                    self._set_messagge_info(
                        'info', _('Click on picking pushpin to lock it')
                    )
                    return False
            if self.picking_id and self.picking_id != self._candidate_picking_selected():
                self._set_messagge_info(
                    'info', _('Click on picking pushpin to lock it')
                )
                return False

            return True

    # ── Fitur 1: Smart Quantity Fill ─────────────────────────────────────────

    def set_product_qty(self):
        """Override untuk smart_qty_fill.

        Dengan smart_qty_fill aktif: hitung sisa demand untuk produk ini.
        Kalau sisa < 1.0 → set product_qty = sisa (misal 0.87 MTR).
        Kalau sisa >= 1.0 → set product_qty = 1.0 (normal).
        """
        super().set_product_qty()

        if not getattr(self.option_group_id, 'smart_qty_fill', False):
            return
        if self.manual_entry or self.is_manual_qty:
            return
        if not self.product_id or not self.picking_id:
            return

        rounding = self._safe_rounding()
        moves = self.picking_id.move_ids.filtered(
            lambda m: m.product_id == self.product_id and m.state != 'cancel'
        )
        total_demand = sum(moves.mapped('product_uom_qty'))
        total_done = sum(moves.mapped('quantity_done'))
        remaining = total_demand - total_done

        if float_compare(remaining, 0.0, precision_rounding=rounding) <= 0:
            return

        if float_compare(remaining, 1.0, precision_rounding=rounding) < 0:
            self.product_qty = float_round(remaining, precision_rounding=rounding)

    # ── Fitur 2: Allow Over Receipt ──────────────────────────────────────────

    def action_done(self):
        """Override untuk allow_over_receipt.

        Dengan allow_over_receipt tidak aktif: kalau qty > demand → notifikasi,
        qty tidak bertambah.
        Dengan allow_over_receipt aktif: qty tetap bertambah tanpa warning.

        Note: method ini juga berisi logika All Scanned Notification di atas.
        Keduanya digabung di sini agar super() hanya dipanggil sekali.
        """
        if not getattr(self.option_group_id, 'allow_over_receipt', False):
            if self.product_id and self.picking_id:
                rounding = self._safe_rounding()
                moves = self.picking_id.move_ids.filtered(
                    lambda m: m.product_id == self.product_id
                    and m.state != 'cancel'
                )
                total_demand = sum(moves.mapped('product_uom_qty'))
                total_done = sum(moves.mapped('quantity_done'))
                remaining = total_demand - total_done

                if float_compare(remaining, 0.0, precision_rounding=rounding) <= 0:
                    self._set_messagge_info(
                        'more_match',
                        _(
                            '%(product)s already fulfilled'
                            ' (%(done)s / %(demand)s %(uom)s)',
                            product=self.product_id.display_name,
                            done=total_done,
                            demand=total_demand,
                            uom=self.product_uom_id.name or '',
                        )
                    )
                    return False

        res = super().action_done()

        # All scanned notification
        if res and self.picking_id:
            moves = self.picking_id.move_ids.filtered(
                lambda m: m.state not in ('done', 'cancel')
            )
            if moves:
                all_fulfilled = all(
                    float_compare(
                        m.quantity_done,
                        m.product_uom_qty,
                        precision_rounding=(
                            m.product_uom.rounding
                            if m.product_uom.rounding > 0 else 0.01
                        ),
                    ) >= 0
                    for m in moves
                )
                if all_fulfilled:
                    self.send_bus_done(
                        'stock_barcodes_scan',
                        'actions_barcode_notification',
                        {
                            'message': _('✅ All scanned, please validate!'),
                            'message_type': 'success',
                            'sticky': True,
                            'res_model': self._name,
                            'res_id': self.id,
                        },
                    )

        return res

    # ── Fix: Lot Check dengan tracking langsung dari DB ──────────────────────

    def check_lot_contidion(self):
        """Override untuk memastikan product tracking dibaca langsung dari DB.

        Root cause: di onchange/dummy environment, self.product_id.tracking
        bisa terbaca sebagai False karena related field product_tracking
        belum ter-fetch. Akibatnya lot check dilewati meskipun produk
        sebenarnya By Lots.

        Fix: baca tracking langsung dari product_id dengan sudo() + refresh
        untuk memaksa fetch dari DB, bukan dari cache.
        """
        if not self.product_id:
            return True

        # Baca tracking langsung dari DB, bypass onchange cache
        tracking = self.product_id.sudo().tracking

        ignore_lot = getattr(
            self.option_group_id, 'ignore_lot_validation', False
        )

        if tracking != 'none' and not self.lot_id and not self.lot_name and not ignore_lot:
            self._set_messagge_info('info', _('Waiting lot'))
            return False

        return True

    def check_option_required(self):
        """Override untuk fix tracking dari cache di check_option_required.

        Root cause: OCA check_option_required memakai self.product_id.tracking
        yang bisa terbaca 'none'/False dari onchange cache meskipun produk
        sebenarnya By Lots. Akibatnya lot dilewati sebelum action_confirm.

        Fix: sebelum cek lot, baca tracking langsung dari DB via sudo().
        """
        if self.product_id:
            # Paksa fetch tracking dari DB sebelum cek option required
            # Ini mencegah cache onchange yang salah membuat lot dilewati
            tracking = self.product_id.sudo().tracking
            # Tulis ke cache wizard agar konsisten untuk cek berikutnya
            if tracking and self.product_id.tracking != tracking:
                self.product_id.invalidate_recordset(['tracking'])

        return super().check_option_required()