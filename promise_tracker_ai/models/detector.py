"""Rule-based promise detector: a sentence with a commitment ("we will send", "kar dunga") and a time ("by Friday", "kal")."""
import re
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.tools import html2plaintext

COMMIT = re.compile(
    r"\b(i|we)\s*(will|'ll|shall|can|am going to|are going to)\b|\b(i|we)'ll\b|\bwill (send|share|deliver|ship|dispatch|call|email|"
    r"update|confirm|revert|reply|get back|arrange|prepare|pay|transfer|fix|visit|complete)\b|\bpromise\b|\bguarantee\b|\bwithout fail\b|"
    r"\b(kar|bhej|de|dikha|bata|bhijwa|karwa|dila)\s?(dunga|dungi|denge|dein ge|doon ga|doon gi|lunga|lungi|lenge)\b|\bho jaye(ga|gi)\b|\bmil jaye(ga|gi)\b",
    re.I)
DAYS = {'monday': 0, 'mon': 0, 'peer': 0, 'tuesday': 1, 'tue': 1, 'mangal': 1, 'wednesday': 2, 'wed': 2, 'budh': 2,
        'thursday': 3, 'thu': 3, 'jumeraat': 3, 'jumerat': 3, 'friday': 4, 'fri': 4, 'jumma': 4, 'juma': 4,
        'saturday': 5, 'sat': 5, 'sunday': 6, 'sun': 6, 'itwar': 6, 'itwaar': 6}
MONTHS = {m: i + 1 for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'])}
KIND_WORDS = [('quote', r'quot|proposal|estimate|price list|rates'), ('delivery', r'deliver|ship|dispatch|courier|stock'),
              ('callback', r'\bcall\b|ring|phone|revert|get back'), ('payment', r'\bpay|payment|transfer|refund|invoice'),
              ('meeting', r'meeting|visit|demo|appointment'), ('document', r'send|share|email|document|file|contract|report')]
EOD = time(18, 0)


def _num(s):
    words = {'a': 1, 'an': 1, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'ten': 10, 'do': 2, 'teen': 3, 'char': 4}
    return int(s) if s.isdigit() else words.get(s.lower(), 0)


def find_due(text, now):
    """Return the due datetime (naive, in the user's local time) for the first time expression found, or None."""
    t = text.lower()
    m = re.search(r'\b(within|in|next|agle)\s+(\d+|a|an|one|two|three|four|five|six|seven|ten|do|teen|char)\s+(hour|hr|day|din|week|hafte|month)s?\b', t)
    if m:
        n, unit = _num(m.group(2)), m.group(3)
        if n:
            if unit in ('hour', 'hr'):
                return now + timedelta(hours=n)
            days = n * {'day': 1, 'din': 1, 'week': 7, 'hafte': 7, 'month': 30}[unit]
            return datetime.combine((now + timedelta(days=days)).date(), EOD)
    if re.search(r'\b(day after tomorrow|parso|parson)\b', t):
        return datetime.combine(now.date() + timedelta(days=2), EOD)
    if re.search(r'\b(tomorrow|tmrw|kal)\b', t):
        return datetime.combine(now.date() + timedelta(days=1), EOD)
    if re.search(r'\b(today|tonight|eod|end of (the )?day|aaj|abhi)\b', t):
        return max(datetime.combine(now.date(), EOD), now + timedelta(hours=1))
    if re.search(r'\b(eow|end of (the )?week|this week|is hafte)\b', t):
        return datetime.combine(now.date() + timedelta(days=(4 - now.weekday()) % 7), EOD)
    if re.search(r'\b(next week|agle hafte)\b', t):
        return datetime.combine(now.date() + timedelta(days=7 - now.weekday()), EOD)
    if re.search(r'\b(end of (the )?month|month end|mahine ke aakhir)\b', t):
        first_next = (now.replace(day=28) + timedelta(days=4)).replace(day=1)
        return datetime.combine(first_next.date() - timedelta(days=1), EOD)
    m = re.search(r'\b(' + '|'.join(sorted(DAYS, key=len, reverse=True)) + r')\b', t)
    if m:
        ahead = (DAYS[m.group(1)] - now.weekday()) % 7 or 7
        return datetime.combine(now.date() + timedelta(days=ahead), EOD)
    m = re.search(r'\b(\d{1,2})(?:st|nd|rd|th)?\s+(' + '|'.join(MONTHS) + r')[a-z]*\b|\b(' + '|'.join(MONTHS) + r')[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b', t)
    if m:
        day, mon = (int(m.group(1)), MONTHS[m.group(2)]) if m.group(1) else (int(m.group(4)), MONTHS[m.group(3)])
        try:
            d = now.date().replace(month=mon, day=day)
            if d < now.date():
                d = d.replace(year=d.year + 1)
            return datetime.combine(d, EOD)
        except ValueError:
            return None
    return None


def detect(text, now):
    """[(sentence, due_local, kind)] for every sentence that is a dated commitment."""
    out = []
    for s in re.split(r'(?<=[.!?\n])\s+', text):
        s = s.strip()
        if len(s) < 8 or not COMMIT.search(s):
            continue
        due = find_due(s, now)
        if due:
            kind = next((k for k, rx in KIND_WORDS if re.search(rx, s, re.I)), 'other')
            out.append((s[:300], due, kind))
    return out


class MailMessage(models.Model):
    _inherit = 'mail.message'

    @api.model_create_multi
    def create(self, vals_list):
        messages = super().create(vals_list)
        icp = self.env['ir.config_parameter'].sudo()
        if icp.get_param('promise_tracker_ai.auto_detect', 'True') != 'False' or icp.get_param('promise_tracker_ai.ai_mode', 'off') != 'off':
            for msg in messages:
                chat_ok = msg.model != 'discuss.channel' or icp.get_param('promise_tracker_ai.detect_chat') == 'True'
                if msg.model and msg.res_id and msg.message_type in ('comment', 'email', 'whatsapp_message') and msg.model != 'pt.promise' and chat_ok:
                    self.env['pt.promise'].sudo()._detect_from_message(msg)
        return messages


class PtPromise(models.Model):
    _inherit = 'pt.promise'

    state = fields.Selection(selection_add=[('suggested', 'To Confirm'), ('open',)], ondelete={'suggested': 'set default'})

    @api.depends('state')
    def _compute_state_order(self):
        super()._compute_state_order()
        for p in self.filtered(lambda r: r.state == 'suggested'):
            p.state_order = -1

    def _detect_from_message(self, msg):
        if self.env['ir.config_parameter'].sudo().get_param('promise_tracker_ai.auto_detect', 'True') == 'False':
            return self.browse()
        user, by_customer = self._pt_owner(msg)
        if not user or self.search_count([('message_src_id', '=', msg.id)]):
            return self.browse()
        tz = pytz.timezone(user.tz or 'UTC')
        sent = pytz.utc.localize(msg.date or fields.Datetime.now())
        now_local = sent.astimezone(tz).replace(tzinfo=None)
        found = detect(re.sub(r'[ \t]+', ' ', html2plaintext(msg.body or '')), now_local)
        if not found:
            return self.browse()
        base = self._defaults_from_message(msg)
        vals = []
        for sentence, due_local, kind in found:
            due_local = self._pt_workday(due_local, sentence, user.company_id)
            due_utc = tz.localize(due_local).astimezone(pytz.utc).replace(tzinfo=None)
            vals.append(dict(base, name=sentence[:120], source_text=sentence, kind=kind, due_date=due_utc,
                             user_id=user.id, source='rule', state='suggested', company_id=user.company_id.id, by_customer=by_customer))
        return self.create(vals)

    def _pt_owner(self, msg):
        """(user who owns the promise, made by the customer?) for a message."""
        return msg.author_id.user_ids.filtered(lambda u: not u.share)[:1], False

    def action_confirm(self):
        self.filtered(lambda p: p.state == 'suggested').write({'state': 'open'})
        return True

    def action_reject(self):
        self.filtered(lambda p: p.state == 'suggested').write({'state': 'cancel'})
        return True
