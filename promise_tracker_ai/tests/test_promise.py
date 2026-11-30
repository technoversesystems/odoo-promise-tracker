from markupsafe import Markup
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPromise(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.P = cls.env['pt.promise']
        cls.partner = cls.env['res.partner'].create({'name': 'Acme'})
        g = cls.env.ref('base.group_user')
        cls.u1 = cls.env['res.users'].create({'name': 'Rep One', 'login': 'pt_rep1', 'groups_id': [(6, 0, [g.id])]})
        cls.u2 = cls.env['res.users'].create({'name': 'Rep Two', 'login': 'pt_rep2', 'groups_id': [(6, 0, [g.id])]})

    def _p(self, hours, user=None):
        return self.P.create({'name': 'Send quote', 'partner_id': self.partner.id, 'user_id': (user or self.env.user).id,
                              'due_date': fields.Datetime.now() + timedelta(hours=hours)})

    def test_keep_on_time_and_late(self):
        p = self._p(5)
        p.action_keep()
        self.assertEqual(p.state, 'kept')
        self.assertFalse(p.late_hours)
        late = self._p(-3)
        self.assertTrue(late.overdue)
        self.assertIn(late, self.P.search([('overdue', '=', True)]))
        late.action_keep()
        self.assertGreaterEqual(late.late_hours, 2.9)

    def test_cron_marks_broken(self):
        late, fine = self._p(-1), self._p(4)
        self.P._cron_mark_broken()
        self.assertEqual(late.state, 'broken')
        self.assertEqual(fine.state, 'open')
        late.action_keep()
        self.assertEqual(late.state, 'kept')

    def test_users_see_only_their_own(self):
        mine = self._p(2, self.u1)
        self._p(2, self.u2)
        P1 = self.P.with_user(self.u1)
        self.assertEqual(P1.search([]), mine)
        with self.assertRaises(AccessError):
            mine.with_user(self.u1).unlink()
        self.assertEqual(len(self.P.search([('partner_id', '=', self.partner.id)])), 2)

    def test_document_link(self):
        p = self._p(1)
        p.write({'res_model': 'res.partner', 'res_id': self.partner.id})
        self.assertEqual(p.document_name, 'Acme')
        self.assertEqual(p.action_open_document()['res_id'], self.partner.id)

    def test_from_message(self):
        lead = self.env['res.partner'].create({'name': 'Gulf Foods', 'email': 'g@example.com'})
        msg = lead.message_post(body=Markup('<p>We will send the revised quotation by Friday. Thanks!</p>'), message_type='comment')
        act = self.P.action_new_from_message(msg.id)
        ctx = act['context']
        self.assertEqual(ctx['default_name'], 'We will send the revised quotation by Friday.')
        self.assertEqual((ctx['default_res_model'], ctx['default_res_id']), ('res.partner', lead.id))
        self.assertEqual(ctx['default_partner_id'], lead.id)
        p = self.P.with_context(ctx).create({})
        self.assertEqual(p.message_src_id, msg)
        self.assertEqual(lead.pt_promise_count, 1)

    def test_rule_detector(self):
        from datetime import datetime
        from ..models.detector import detect, find_due
        now = datetime(2026, 11, 4, 10, 0)  # Wednesday
        self.assertEqual(find_due('by Friday', now), datetime(2026, 11, 6, 18, 0))
        self.assertEqual(find_due('tomorrow', now).date().day, 5)
        self.assertEqual(find_due('within 3 days', now).date().day, 7)
        self.assertEqual(find_due('in 2 hours', now), datetime(2026, 11, 4, 12, 0))
        self.assertEqual(find_due('on 15 Nov', now).date().day, 15)
        self.assertEqual(find_due('next week', now).date().day, 9)
        found = detect('Thanks for the call. We will send the revised quotation by Friday. Weather is nice today.', now)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][2], 'quote')
        self.assertTrue(detect('Main kal tak invoice bhej dunga', now))
        self.assertFalse(detect('The meeting was on Friday.', now))

    def test_rule_detector_on_post(self):
        user = self.u1
        user.tz = 'Asia/Karachi'
        partner = self.env['res.partner'].create({'name': 'Noor Retail'})
        msg = partner.with_user(user).sudo().message_post(body=Markup('<p>Sure, I will call you back tomorrow.</p>'), message_type='comment',
                                                          author_id=user.partner_id.id)
        p = self.P.search([('message_src_id', '=', msg.id)])
        self.assertEqual((p.state, p.source, p.kind, p.user_id), ('suggested', 'rule', 'callback', user))
        self.assertEqual(p.partner_id, partner)
        p.action_confirm()
        self.assertEqual(p.state, 'open')

    def test_ai_detector(self):
        from unittest.mock import patch
        icp = self.env['ir.config_parameter'].sudo()
        icp.set_param('promise_tracker_ai.ai_mode', 'fallback')
        partner = self.env['res.partner'].create({'name': 'Lina Parts'})
        msg = partner.with_user(self.u1).sudo().message_post(body=Markup('<p>Let me get back to you once I check with the warehouse.</p>'),
                                                             message_type='comment', author_id=self.u1.partner_id.id)
        job = self.env['pt.ai.queue'].search([('message_id', '=', msg.id)])
        self.assertTrue(job)
        answer = '{"promises": [{"text": "Let me get back to you once I check with the warehouse.", "due": "%s", "kind": "callback"}]}' % (fields.Datetime.now() + timedelta(days=2)).strftime('%Y-%m-%d 18:00')
        with patch.object(type(self.env['pt.ai.queue']), '_ai_call', return_value=answer):
            self.env['pt.ai.queue']._cron_process()
        p = self.P.search([('message_src_id', '=', msg.id)])
        self.assertEqual((p.source, p.state, p.kind, job.state, job.found), ('ai', 'suggested', 'callback', 'done', 1))
        icp.set_param('promise_tracker_ai.ai_mode', 'off')

    def test_workday_and_reminder(self):
        from datetime import datetime
        co = self.env.company
        co.pt_weekend = 'sat_sun'
        sat = datetime(2026, 11, 7, 18, 0)
        self.assertEqual(self.P._pt_workday(sat, 'I will send it tomorrow', co).weekday(), 0)
        self.assertEqual(self.P._pt_workday(sat, 'I will come on Saturday', co), sat)
        co.pt_remind_hours = 2
        p = self.P.create({'name': 'Call Acme', 'user_id': self.u1.id, 'due_date': fields.Datetime.now() + timedelta(hours=1)})
        p._cron_remind()
        self.assertTrue(p.reminded)
        self.assertEqual(len(p.activity_ids), 1)
        p._cron_remind()
        self.assertEqual(len(p.activity_ids), 1)
        p.due_date = fields.Datetime.now() + timedelta(days=3)
        self.assertFalse(p.reminded)

    def test_alert_and_digest(self):
        self.u1.email = 'rep1@example.com'
        p = self.P.create({'name': 'Send rates', 'user_id': self.u1.id, 'partner_id': self.partner.id,
                           'due_date': fields.Datetime.now() - timedelta(hours=1)})
        self.P._cron_mark_broken()
        self.assertEqual(p.state, 'broken')
        self.assertIn(self.u1.partner_id, p.message_ids[0].partner_ids)
        self.P._cron_digest()
        mail = self.env['mail.mail'].sudo().search([('email_to', 'ilike', 'rep1@example.com'), ('subject', '=', 'Your promises today')])
        self.assertTrue(mail)
        self.assertIn('Send rates', mail.body_html)

    def test_scorecard(self):
        a = self.P.create({'name': 'A', 'user_id': self.u1.id, 'partner_id': self.partner.id, 'due_date': fields.Datetime.now() + timedelta(days=1)})
        b = self.P.create({'name': 'B', 'user_id': self.u1.id, 'partner_id': self.partner.id, 'due_date': fields.Datetime.now() - timedelta(hours=2)})
        a.action_keep()
        self.P._cron_mark_broken()
        self.assertEqual((a.kept_pct, a.on_time_pct, b.state, b.kept_pct), (100, 100, 'broken', 0))
        self.partner.invalidate_recordset(['pt_keep_rate'])
        self.assertEqual(self.partner.pt_keep_rate, 50)
        res = self.P.read_group([('id', 'in', (a | b).ids)], ['kept_pct:avg'], [])
        self.assertEqual(res[0]['kept_pct'], 50)

    def test_auto_keep(self):
        self.env['pt.keep.rule'].create({'name': 'Has note', 'model_name': 'res.partner', 'domain': "[('comment', '!=', False)]"})
        self.env['pt.keep.rule'].create({'name': 'Bad', 'model_name': 'res.partner', 'domain': "[('no_such_field', '=', 1)]"})
        due = fields.Datetime.now() + timedelta(days=1)
        p = self.P.create({'name': 'Note', 'user_id': self.u1.id, 'res_model': 'res.partner', 'res_id': self.partner.id, 'due_date': due})
        self.P._cron_auto_keep()
        self.assertEqual(p.state, 'open')
        self.partner.comment = 'done'
        self.P._cron_auto_keep()
        self.assertEqual(p.state, 'kept')
        q = self.P.create({'name': 'Send file', 'kind': 'document', 'user_id': self.u1.id, 'res_model': 'res.partner',
                           'res_id': self.partner.id, 'due_date': due})
        att = self.env['ir.attachment'].create({'name': 'a.txt', 'raw': b'x'})
        self.partner.with_user(self.u1).sudo().message_post(body='here', attachment_ids=[att.id], message_type='comment',
                                                            author_id=self.u1.partner_id.id)
        self.assertEqual(q.state, 'kept')

    def test_chat_and_customer(self):
        icp = self.env['ir.config_parameter'].sudo()
        icp.set_param('promise_tracker_ai.detect_chat', 'True')
        icp.set_param('promise_tracker_ai.detect_customer', 'True')
        chat = self.env['mail.channel'].with_user(self.u1).browse(self.env['mail.channel'].with_user(self.u1).channel_get([self.u2.partner_id.id])['id'])
        msg = chat.message_post(body=Markup('<p>I will send you the report tomorrow.</p>'), message_type='comment')
        p = self.P.search([('message_src_id', '=', msg.id)])
        self.assertEqual((p.user_id, p.partner_id, p.by_customer), (self.u1, self.u2.partner_id, False))
        cust = self.env['res.partner'].create({'name': 'Buyer', 'email': 'b@example.com', 'user_id': self.u1.id})
        msg = cust.message_post(body=Markup('<p>We will pay the invoice on Friday.</p>'), message_type='email', author_id=cust.id)
        p = self.P.search([('message_src_id', '=', msg.id)])
        self.assertEqual((p.user_id, p.by_customer, p.kind), (self.u1, True, 'payment'))

    def test_settings_rules_off(self):
        self.env['res.config.settings'].create({'pt_auto_detect': False}).execute()
        self.assertEqual(self.env['ir.config_parameter'].sudo().get_param('promise_tracker_ai.auto_detect'), 'False')
        self.assertFalse(self.env['res.config.settings'].default_get(['pt_auto_detect']).get('pt_auto_detect'))
        self.env['res.config.settings'].create({'pt_auto_detect': True}).execute()
        self.assertEqual(self.env['ir.config_parameter'].sudo().get_param('promise_tracker_ai.auto_detect'), 'True')
