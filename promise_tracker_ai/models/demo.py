"""Demo promises (loaded with demo data, or by hand: env['pt.promise']._pt_demo())."""
from datetime import timedelta

from odoo import api, fields, models

DEMO = [  # name, customer, kind, due offset (hours), final state, late hours, source, by customer
    ('Send the quotation for 200 office chairs', 'Gemini Furniture', 'quote', -70, 'kept', 0, 'rule', False),
    ('Call back about the delayed shipment', 'Azure Interior', 'callback', -50, 'kept', 3.5, 'ai', False),
    ('Deliver the 40 laptops to the warehouse', 'Deco Addict', 'delivery', -30, 'broken', 0, 'rule', False),
    ('Share the signed service contract', 'Ready Mat', 'document', -20, 'kept', 0, 'manual', False),
    ('Refund the damaged items', 'Lumber Inc', 'payment', -8, 'broken', 0, 'rule', False),
    ('Visit the site for the installation demo', 'Wood Corner', 'meeting', 3, 'open', 0, 'manual', False),
    ('Send the revised price list', 'Gemini Furniture', 'quote', 20, 'open', 0, 'ai', False),
    ('Confirm the delivery date with the courier', 'Azure Interior', 'delivery', 44, 'open', 0, 'rule', False),
    ('We will pay invoice INV/2026/0042 on Friday', 'Deco Addict', 'payment', 60, 'open', 0, 'rule', True),
    ('I will email the product catalogue tomorrow', 'Ready Mat', 'document', 26, 'suggested', 0, 'rule', False),
    ('Let me check stock and get back to you', 'Lumber Inc', 'callback', 30, 'suggested', 0, 'ai', False),
]


class PtPromise(models.Model):
    _inherit = 'pt.promise'

    @api.model
    def _pt_demo(self):
        now = fields.Datetime.now()
        Partner = self.env['res.partner']
        Users = self.env['res.users'].with_context(no_reset_password=True)
        group = self.env.ref('promise_tracker_ai.group_promise_user')
        users = self.env['res.users']
        for name, login in (('Sara Malik', 'pt_demo_sara'), ('Daniel Brooks', 'pt_demo_daniel'), ('Aisha Khan', 'pt_demo_aisha')):
            users |= Users.search([('login', '=', login)]) or Users.create({'name': name, 'login': login, 'groups_id': [(4, group.id)]})
        for i, (name, cust, kind, hours, state, late, source, by_cust) in enumerate(DEMO):
            partner = Partner.search([('name', '=', cust)], limit=1) or Partner.create({'name': cust, 'is_company': True})
            p = self.create({'name': name, 'partner_id': partner.id, 'kind': kind, 'source': source, 'by_customer': by_cust,
                             'user_id': users[i % len(users)].id, 'due_date': now + timedelta(hours=hours), 'priority': '1' if i % 3 == 0 else '0',
                             'source_text': name if source != 'manual' else False, 'state': 'suggested' if state == 'suggested' else 'open'})
            if state == 'kept':
                p.write({'state': 'kept', 'done_date': p.due_date + timedelta(hours=late) - timedelta(hours=1 if not late else 0), 'late_hours': late})
            elif state == 'broken':
                p.write({'state': 'broken'})
        return True
