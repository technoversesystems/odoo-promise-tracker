"""Working days (detected due dates never land on the weekend) and reminders before the due date."""
import re
from datetime import timedelta

from odoo import api, fields, models

WEEKENDS = {'sat_sun': (5, 6), 'fri_sat': (4, 5), 'sun': (6,), 'fri': (4,), 'none': ()}
DAY_WORDS = {4: r'fri|jumm?a', 5: r'sat', 6: r'sun|itwaa?r'}


class ResCompany(models.Model):
    _inherit = 'res.company'

    pt_weekend = fields.Selection([('sat_sun', 'Saturday and Sunday'), ('fri_sat', 'Friday and Saturday'), ('sun', 'Sunday only'),
                                   ('fri', 'Friday only'), ('none', 'No weekend')], string='Weekend', default='sat_sun')
    pt_remind_hours = fields.Integer('Remind before due (hours)', default=2)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pt_weekend = fields.Selection(related='company_id.pt_weekend', readonly=False)
    pt_remind_hours = fields.Integer(related='company_id.pt_remind_hours', readonly=False)


class PtPromise(models.Model):
    _inherit = 'pt.promise'

    reminded = fields.Boolean(copy=False)

    @api.model
    def _pt_workday(self, due_local, sentence, company):
        """Move a detected due date off the weekend, unless the writer named that day on purpose."""
        weekend = WEEKENDS.get(company.pt_weekend or 'sat_sun', ())
        if len(weekend) >= 7 or due_local.weekday() not in weekend:
            return due_local
        if re.search(r'\b(%s)' % DAY_WORDS.get(due_local.weekday(), '$^'), sentence or '', re.I):
            return due_local
        while due_local.weekday() in weekend:
            due_local += timedelta(days=1)
        return due_local

    def write(self, vals):
        if 'due_date' in vals and 'reminded' not in vals:
            vals['reminded'] = False
        return super().write(vals)

    @api.model
    def _cron_remind(self):
        now = fields.Datetime.now()
        todo = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        for p in self.search([('state', '=', 'open'), ('reminded', '=', False), ('due_date', '>', now), ('user_id', '!=', False)]):
            hours = p.company_id.pt_remind_hours or 0
            if hours <= 0 or p.due_date > now + timedelta(hours=hours):
                continue
            p.activity_schedule(activity_type_id=todo.id if todo else False, user_id=p.user_id.id, date_deadline=p.due_date.date(),
                                summary='Promise due soon: %s' % p.name[:80])
            p.reminded = True
