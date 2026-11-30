"""Alerts when a promise breaks and a daily digest e-mail for each person (managers also get the team view)."""
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import api, fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    pt_alert_managers = fields.Boolean('Alert managers when a promise breaks', default=True)
    pt_digest = fields.Boolean('Daily promise digest e-mail', default=True)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pt_alert_managers = fields.Boolean(related='company_id.pt_alert_managers', readonly=False)
    pt_digest = fields.Boolean(related='company_id.pt_digest', readonly=False)


class PtPromise(models.Model):
    _inherit = 'pt.promise'

    def _pt_managers(self, company):
        group = self.env.ref('promise_tracker_ai.group_promise_manager')
        return group.sudo().all_user_ids.filtered(lambda u: company in u.company_ids and not u.share)

    @api.model
    def _cron_mark_broken(self):
        before = self.search([('state', '=', 'open'), ('due_date', '<', fields.Datetime.now() - timedelta(minutes=1))])
        res = super()._cron_mark_broken()
        for p in before.filtered(lambda r: r.state == 'broken'):
            partners = p.user_id.partner_id
            if p.company_id.pt_alert_managers:
                partners |= self._pt_managers(p.company_id).partner_id
            if partners:
                p.message_post(body=Markup('<p>%s</p>') % ('Promise broken: "%s" for %s was due %s.' % (
                    p.name, p.partner_id.display_name or '-', fields.Datetime.to_string(p.due_date))),
                    partner_ids=partners.ids, subtype_xmlid='mail.mt_comment', message_type='notification')
        return res

    def _pt_rows(self, title):
        if not self:
            return Markup('')
        rows = Markup('').join(Markup('<tr><td style="padding:4px 8px">%s</td><td style="padding:4px 8px">%s</td>'
                                      '<td style="padding:4px 8px">%s</td><td style="padding:4px 8px">%s</td></tr>') % (
            p.name, p.partner_id.display_name or '', p.user_id.name or '', fields.Datetime.to_string(p.due_date)[:16]) for p in self)
        return Markup('<h3 style="margin:16px 0 6px">%s (%d)</h3><table style="border-collapse:collapse;font-size:13px">'
                      '<tr style="background:#f1f3f5"><th align="left">Promise</th><th align="left">Customer</th>'
                      '<th align="left">By</th><th align="left">Due</th></tr>%s</table>') % (title, len(self), rows)

    def _pt_digest_body(self, now, prefix=''):
        end = now + timedelta(days=1)
        body = (self.filtered(lambda p: p.state == 'suggested')._pt_rows(prefix + 'To confirm')
                + self.filtered(lambda p: p.state == 'broken' and p.write_date >= now - timedelta(days=1))._pt_rows(prefix + 'Broken in the last 24 hours')
                + self.filtered(lambda p: p.state == 'open' and p.due_date < end)._pt_rows(prefix + 'Due in the next 24 hours'))
        return body

    @api.model
    def _cron_digest(self):
        now = fields.Datetime.now()
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url')
        Mail = self.env['mail.mail'].sudo()
        domain = [('state', 'in', ('suggested', 'open', 'broken'))]
        for company in self.env['res.company'].search([('pt_digest', '=', True)]):
            promises = self.sudo().search(domain + [('company_id', 'in', (company.id, False))])
            managers = self._pt_managers(company)
            for user in (promises.user_id | managers).filtered(lambda u: u.email and not u.share):
                body = promises.filtered(lambda p: p.user_id == user)._pt_digest_body(now)
                if user in managers:
                    body += promises.filtered(lambda p: p.user_id != user and p.state != 'suggested')._pt_digest_body(now, 'Team: ')
                if not body:
                    continue
                html = Markup('<div style="font-family:Arial,sans-serif"><p>Hello %s, here are your promises for today.</p>%s'
                              '<p style="margin-top:16px"><a href="%s/odoo/action-promise_tracker_ai.pt_promise_action">Open Promises</a></p></div>') % (
                    user.name, body, base_url)
                Mail.create({'subject': 'Your promises today', 'body_html': html, 'email_to': user.email_formatted,
                             'email_from': company.email_formatted or user.email_formatted, 'auto_delete': True})
