import re
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import html2plaintext


class PtPromise(models.Model):
    _inherit = 'pt.promise'

    @api.model
    def _defaults_from_message(self, message):
        """Default values for a promise made in a chatter message."""
        text = re.sub(r'\s+', ' ', html2plaintext(message.body or '')).strip()
        first = re.split(r'(?<=[.!?])\s', text, maxsplit=1)[0] if text else ''
        record = self.env[message.model].browse(message.res_id).exists() if message.model and message.res_id else None
        partner = False
        if record:
            for f in ('partner_id', 'commercial_partner_id'):
                if f in record._fields and record._fields[f].comodel_name == 'res.partner' and record[f]:
                    partner = record[f].id
                    break
            if not partner and record._name == 'res.partner':
                partner = record.id
        if not partner and message.author_id and not message.author_id.user_ids:
            partner = message.author_id.id
        author_user = message.author_id.user_ids[:1]
        return {
            'name': (first or _('Promise'))[:120],
            'source_text': text[:2000],
            'message_src_id': message.id,
            'res_model': message.model,
            'res_id': message.res_id,
            'partner_id': partner,
            'user_id': (author_user or self.env.user).id,
            'due_date': fields.Datetime.now() + timedelta(days=1),
        }

    @api.model
    def action_new_from_message(self, message_id):
        message = self.env['mail.message'].browse(message_id).exists()
        if not message:
            raise UserError(_('This message no longer exists.'))
        message.check_access_rights('read')
        message.check_access_rule('read')
        ctx = {'default_%s' % k: v for k, v in self._defaults_from_message(message).items()}
        return {'type': 'ir.actions.act_window', 'name': _('Track as Promise'), 'res_model': 'pt.promise',
                'views': [(False, 'form')], 'target': 'new', 'context': ctx}


class ResPartner(models.Model):
    _inherit = 'res.partner'

    pt_promise_count = fields.Integer('Promises', compute='_compute_pt_promise_count')

    def _compute_pt_promise_count(self):
        data = {g['partner_id'][0]: g['partner_id_count'] for g in self.env['pt.promise'].read_group([('partner_id', 'in', self.ids)], ['partner_id'], ['partner_id'])}
        for p in self:
            p.pt_promise_count = data.get(p.id, 0)

    def action_view_pt_promises(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Promises'), 'res_model': 'pt.promise',
                'view_mode': 'list,kanban,form', 'views': [(False, 'list'), (False, 'kanban'), (False, 'form')],
                'domain': [('partner_id', 'child_of', self.commercial_partner_id.id)],
                'context': {'default_partner_id': self.id}}
