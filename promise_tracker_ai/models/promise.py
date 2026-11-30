from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

KINDS = [('delivery', 'Delivery'), ('quote', 'Quotation'), ('callback', 'Call back'), ('payment', 'Payment'),
         ('document', 'Send document'), ('meeting', 'Meeting'), ('other', 'Other')]


class PtPromise(models.Model):
    _name = 'pt.promise'
    _description = 'Promise'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'state_order, due_date, id desc'

    name = fields.Char('Promise', required=True, tracking=True)
    description = fields.Text()
    kind = fields.Selection(KINDS, default='other', required=True, tracking=True)
    priority = fields.Selection([('0', 'Normal'), ('1', 'Important'), ('2', 'Urgent')], default='0')
    user_id = fields.Many2one('res.users', 'Promised by', default=lambda s: s.env.user, required=True, tracking=True, index=True)
    partner_id = fields.Many2one('res.partner', 'Promised to', tracking=True, index=True)
    company_id = fields.Many2one('res.company', default=lambda s: s.env.company, required=True)
    due_date = fields.Datetime('Due', required=True, tracking=True, index=True)
    done_date = fields.Datetime('Kept on', readonly=True, copy=False)
    state = fields.Selection([('open', 'Open'), ('kept', 'Kept'), ('broken', 'Broken'), ('cancel', 'Cancelled')],
                             default='open', required=True, tracking=True, index=True, copy=False)
    state_order = fields.Integer(compute='_compute_state_order', store=True)
    res_model = fields.Char('Document model', index=True)
    res_id = fields.Many2oneReference('Document ID', model_field='res_model', index=True)
    document_name = fields.Char(compute='_compute_document_name')
    message_src_id = fields.Many2one('mail.message', 'Source message', ondelete='set null', copy=False)
    source = fields.Selection([('manual', 'Manual'), ('rule', 'Detected by rule'), ('ai', 'Detected by AI')],
                              default='manual', required=True)
    source_text = fields.Text('Exact words', help='The sentence in which the promise was made.')
    overdue = fields.Boolean(compute='_compute_overdue', search='_search_overdue')
    late_hours = fields.Float('Late by (hours)', readonly=True, copy=False)
    color = fields.Integer(compute='_compute_color')

    @api.depends('state')
    def _compute_state_order(self):
        order = {'open': 0, 'broken': 1, 'kept': 2, 'cancel': 3}
        for p in self:
            p.state_order = order.get(p.state, 9)

    @api.depends('res_model', 'res_id')
    def _compute_document_name(self):
        for p in self:
            rec = p._document()
            p.document_name = rec.display_name if rec else False

    @api.depends('state', 'due_date')
    def _compute_overdue(self):
        now = fields.Datetime.now()
        for p in self:
            p.overdue = p.state == 'open' and bool(p.due_date) and p.due_date < now

    def _search_overdue(self, operator, value):
        if operator in ('in', 'not in'):
            truthy = any(value) if isinstance(value, (list, tuple, set)) else bool(value)
            positive = truthy if operator == 'in' else not truthy
        else:
            positive = bool(value) if operator == '=' else not bool(value)
        dom = [('state', '=', 'open'), ('due_date', '<', fields.Datetime.now())]
        return dom if positive else ['!', '&'] + dom

    @api.depends('state', 'overdue')
    def _compute_color(self):
        for p in self:
            p.color = {'kept': 10, 'broken': 1, 'cancel': 0}.get(p.state, 2 if p.overdue else 4)

    def _document(self):
        self.ensure_one()
        if self.res_model and self.res_id and self.res_model in self.env:
            rec = self.env[self.res_model].browse(self.res_id).exists()
            if rec and rec.check_access_rights('read', raise_exception=False) and rec._filter_access_rules('read'):
                return rec
        return False

    def action_keep(self):
        now = fields.Datetime.now()
        for p in self.filtered(lambda r: r.state in ('open', 'broken')):
            vals = {'state': 'kept', 'done_date': now}
            if p.due_date and now > p.due_date:
                vals['late_hours'] = round((now - p.due_date).total_seconds() / 3600, 1)
            p.write(vals)
        return True

    def action_cancel(self):
        self.filtered(lambda r: r.state != 'kept').write({'state': 'cancel'})
        return True

    def action_reopen(self):
        self.write({'state': 'open', 'done_date': False, 'late_hours': 0})
        return True

    def action_open_document(self):
        self.ensure_one()
        rec = self._document()
        if not rec:
            raise UserError(_('The document is not available.'))
        return {'type': 'ir.actions.act_window', 'res_model': rec._name, 'res_id': rec.id, 'views': [(False, 'form')]}

    @api.model
    def _cron_mark_broken(self):
        """Open promises past their due date become broken; they can still be kept late from there."""
        late = self.search([('state', '=', 'open'), ('due_date', '<', fields.Datetime.now() - timedelta(minutes=1))])
        for p in late:
            p.state = 'broken'
            p.message_post(body=_('This promise was not kept by its due date.'), subtype_xmlid='mail.mt_note')
        return len(late)
