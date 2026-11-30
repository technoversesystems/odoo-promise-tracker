"""More sources: Discuss chats and WhatsApp (both live in discuss.channel), and promises customers make in incoming e-mails."""
from odoo import api, fields, models

P = 'promise_tracker_ai.'


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pt_detect_chat = fields.Boolean('Detect in Discuss chats and WhatsApp', config_parameter=P + 'detect_chat')
    pt_detect_customer = fields.Boolean('Track customer promises in incoming e-mails', config_parameter=P + 'detect_customer')


class PtPromise(models.Model):
    _inherit = 'pt.promise'

    by_customer = fields.Boolean('Promised by customer', help='The customer made this promise to us (e.g. "we will pay on Friday").')

    def _pt_owner(self, msg):
        user, by_customer = super()._pt_owner(msg)
        if user or msg.message_type != 'email' or msg.model == 'discuss.channel':
            return user, by_customer
        if self.env['ir.config_parameter'].sudo().get_param(P + 'detect_customer') != 'True':
            return user, by_customer
        record = self.env[msg.model].browse(msg.res_id).exists()
        owner = record['user_id'] if record and 'user_id' in record._fields and record._fields['user_id'].comodel_name == 'res.users' else False
        return (owner, True) if owner and not owner.share else (user, by_customer)

    @api.model
    def _defaults_from_message(self, message):
        vals = super()._defaults_from_message(message)
        if message.model == 'discuss.channel' and not vals.get('partner_id'):
            channel = self.env['discuss.channel'].sudo().browse(message.res_id).exists()
            partner = channel['whatsapp_partner_id'] if channel and 'whatsapp_partner_id' in channel._fields else False
            if not partner and channel:
                partner = channel.channel_member_ids.partner_id.filtered(lambda p: p != message.author_id)[:1]
            vals['partner_id'] = partner.id if partner else False
        return vals

