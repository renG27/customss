from odoo import models, fields


class StockBarcodesOptionGroup(models.Model):
    _inherit = 'stock.barcodes.option.group'

    ignore_lot_validation = fields.Boolean(
        string="Ignore Lot Validation",
        help="If checked, the system will not force the user to scan a Lot, "
             "even if the product requires it.",
    )

    smart_qty_fill = fields.Boolean(
        string="Smart Quantity Fill",
        help="If checked, each scan fills quantity toward the demand instead of "
             "always adding +1. The last scan auto-completes the remaining decimal "
             "(e.g. demand 3.87 MTR: scan 3 → 3.00, scan 4 → 3.87).",
    )

    allow_over_receipt = fields.Boolean(
        string="Allow Over Receipt",
        help="If checked, scanning beyond the demanded quantity is allowed — "
             "the extra quantity is recorded as-is. "
             "If unchecked, scanning beyond demand shows a warning and qty is not increased.",
    )
