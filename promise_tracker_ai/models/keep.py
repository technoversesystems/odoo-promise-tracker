"""Auto-keep: a promise is kept when its linked document reaches the promised state, or when its owner sends a file on it."""
import logging

from odoo import api, fields, models
from odoo.tools.safe_eval import safe_eval

_logger = logging.getLogger(__name__)


class PtKeepRule(models.Model):
    _name = 'pt.keep.rule'
    _description = 'Promise auto-keep rule'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    model_name = fields.Char('Document model', required=True, help='Technical name, e.g. sale.order. Rules for apps that are not installed are skipped.')
    kind = fields.Selection(lambda self: [('any', 'Any type')] + self.env['pt.promise']._fields['kind'].selection,
                            string='Promise type', required=True, default='any')
    domain = fields.Char('Done when', required=True, default='[]', help="The document matches this domain, e.g. [('state', '=', 'done')]")


class PtPromise(models.Model):
    _inherit = 'pt.promise'

    def _pt_auto_keep(self, note):
        for p in self:
            p.action_keep()
            p.message_post(body=note, subtype_xmlid='mail.mt_note')

    @api.model
    def _cron_auto_keep(self):
        kept = self.browse()
        for rule in self.env['pt.keep.rule'].search([]):
            if rule.model_name not in self.env:
                continue
            dom = [('state', 'in', ('open', 'broken')), ('res_model', '=', rule.model_name)]
            if rule.kind != 'any':
                dom.append(('kind', '=', rule.kind))
            promises = self.search(dom) - kept
            if not promises:
                continue
            try:
                done = set(self.env[rule.model_name].sudo().search(safe_eval(rule.domain) + [('id', 'in', promises.mapped('res_id'))]).ids)
            except Exception as e:  # field missing in this version or bad domain: skip the rule, keep the others running
                _logger.info('Promise keep rule %s skipped: %s', rule.name, e)
                continue
            hit = promises.filtered(lambda p: p.res_id in done)
            hit._pt_auto_keep('Kept automatically: the document matched "%s".' % rule.name)
            kept |= hit
        return kept


class MailMessage(models.Model):
    _inherit = 'mail.message'

    @api.model_create_multi
    def create(self, vals_list):
        messages = super().create(vals_list)
        for msg in messages.filtered(lambda m: m.model and m.res_id and m.attachment_ids and m.message_type in ('email', 'comment', 'email_outgoing')):
            user = msg.author_id.user_ids.filtered(lambda u: not u.share)[:1]
            if user:
                promises = self.env['pt.promise'].sudo().search([('res_model', '=', msg.model), ('res_id', '=', msg.res_id), ('user_id', '=', user.id),
                                                                 ('state', 'in', ('open', 'broken')), ('kind', 'in', ('quote', 'document'))])
                promises._pt_auto_keep('Kept automatically: a file was sent on the document.')
        return messages
