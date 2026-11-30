"""Scorecard: keep rate and on-time rate, as averaged measures for pivot/graph and as a stat on the customer."""
from odoo import api, fields, models


class PtPromise(models.Model):
    _inherit = 'pt.promise'

    kept_pct = fields.Float('Keep rate (%)', compute='_compute_score', store=True, group_operator='avg')
    on_time_pct = fields.Float('On-time rate (%)', compute='_compute_score', store=True, group_operator='avg')
    late_hours = fields.Float(group_operator='avg')

    @api.depends('state', 'late_hours')
    def _compute_score(self):
        for p in self:
            p.kept_pct = 100.0 if p.state == 'kept' else 0.0
            p.on_time_pct = 100.0 if p.state == 'kept' and not p.late_hours else 0.0


class ResPartner(models.Model):
    _inherit = 'res.partner'

    pt_keep_rate = fields.Float('Promise keep rate (%)', compute='_compute_pt_keep_rate')

    def _compute_pt_keep_rate(self):
        data = {g['partner_id'][0]: (g['partner_id_count'], g['kept_pct']) for g in self.env['pt.promise'].read_group(
            [('partner_id', 'in', self.ids), ('state', 'in', ('kept', 'broken'))], ['kept_pct:sum'], ['partner_id'])}
        for p in self:
            n, k = data.get(p.id, (0, 0))
            p.pt_keep_rate = round(k / n, 1) if n else 0.0
