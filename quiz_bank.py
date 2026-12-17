"""Programming quiz bank for everyone: five sections of graded quiz polls, progress per user,
a visitor count for the owners, and a paid unlock after the free questions (Telegram Stars or manual activation)."""
import html
import json
import logging
import random
import re
from contextlib import suppress
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, Message

from premium_emoji import EmojiMap, norm as norm_emoji, parse_map, used_emoji
from quiz_schedule import code_html

PACK_RE = re.compile(r'(?:https?://)?(?:t\.me/|telegram\.me/)?(?:addemoji/)?([A-Za-z0-9_]{1,64})/?')

BANK_DIR = Path(__file__).resolve().parent / 'question_bank'
LEVELS = ('easy', 'medium', 'hard', 'expert')
LEVEL_ICON = {'easy': '🟢', 'medium': '🟡', 'hard': '🟠', 'expert': '🔴'}
LEVEL_NAME = {'easy': ('سهل', 'Easy'), 'medium': ('متوسط', 'Medium'), 'hard': ('صعب', 'Hard'),
              'expert': ('صعب جداً', 'Expert')}
# Order of the menu; each name is (Arabic, English).
SECTIONS = {
    'cpp': ('C++', 'C++'),
    'java': ('Java', 'Java'),
    'python': ('Python', 'Python'),
    'algorithms': ('الخوارزميات والمنطق', 'Algorithms & Logic'),
    'problem_solving': ('حل المشكلات', 'Problem Solving'),
}
# Free questions per user, counted across all sections. Each section's first questions follow FREE_MIX.
FREE_LIMIT = 50
FREE_MIX = {'easy': 10, 'medium': 20, 'hard': 10, 'expert': 10}
DEFAULT_STARS_PRICE = 100
KEEP_POLLS = 5000  # how many open poll ids to remember for answers
TG_ANON = 1087968824  # Telegram's anonymous-admin account; never a visitor

# Ordinary emoji used when no premium (custom) emoji id is set in .env for that key.
FALLBACK = {
    'bank': '🧠', 'cpp': '💠', 'java': '☕', 'python': '🐍', 'algorithms': '🧩', 'problem_solving': '🎯',
    'next': '➡️', 'start': '▶️', 'sections': '📚', 'restart': '🔄', 'star': '⭐', 'contact': '💬',
    'request': '📨', 'stats': '📊', 'lock': '🔒', 'trophy': '🏆', 'check': '✅', 'back': '⬅️',
    'gift': '🎁', 'chart': '📈', 'users': '👥', 'new': '🆕', 'fire': '🔥',
}

TEXT = {
    'menu_bank': ('اختبارات البرمجة', 'Programming quizzes'),
    'menu_stats': ('الإحصائيات', 'Statistics'),
    'home': ('<b>{e_bank} اختبارات البرمجة</b>\n'
             '5 أقسام، بكل قسم 150 سؤال بيبلشوا سهلين وبيصعبوا شوي شوي. كل سؤال بيجيك تصويت، '
             'بتجاوب وبيطلعلك الجواب الصح مع الشرح فوراً.\n\n'
             '{e_chart} <b>تقدّمك:</b> {done} سؤال · {right} صح ({pct}%)\n{access}',
             '<b>{e_bank} Programming quizzes</b>\n'
             '5 sections of 150 questions each, from easy to expert. Every question is a quiz poll: '
             'answer it and see the right answer with an explanation right away.\n\n'
             '{e_chart} <b>Your progress:</b> {done} questions · {right} right ({pct}%)\n{access}'),
    'free_left': ('{e_gift} <b>المجاني:</b> باقيلك {left} من {limit} سؤال', '{e_gift} <b>Free:</b> {left} of {limit} questions left'),
    'unlocked': ('{e_star} <b>حسابك مفعّل:</b> كل الأسئلة مفتوحة', '{e_star} <b>Unlocked:</b> every question is open'),
    'owner_free': ('{e_star} <b>صاحب البوت:</b> كل الأسئلة مفتوحة', '{e_star} <b>Owner:</b> every question is open'),
    'section': ('<b>{icon} {name}</b>\n\n'
                '📝 <b>الأسئلة:</b> {pos}/{total}\n'
                '✅ <b>الصح:</b> {right} من {answered} ({pct}%)\n\n'
                '<b>حسب المستوى</b>\n{levels}\n\n{next}',
                '<b>{icon} {name}</b>\n\n'
                '📝 <b>Questions:</b> {pos}/{total}\n'
                '✅ <b>Right:</b> {right} of {answered} ({pct}%)\n\n'
                '<b>By level</b>\n{levels}\n\n{next}'),
    'level_line': ('{icon} {name}: {right}/{answered}', '{icon} {name}: {right}/{answered}'),
    'next_level': ('السؤال الجاي: {icon} {name}', 'Next question: {icon} {name}'),
    'section_done': ('{e_trophy} خلّصت كل أسئلة هالقسم!', '{e_trophy} You finished every question in this section!'),
    'begin': ('ابدأ', 'Start'),
    'resume': ('كمّل', 'Continue'),
    'restart': ('ابدأ القسم من الأول', 'Restart this section'),
    'sections': ('الأقسام', 'Sections'),
    'next': ('السؤال التالي', 'Next question'),
    'back_menu': ('القائمة', 'Menu'),
    'reset_ask': ('أكيد بدك تبلّش «{name}» من الأول؟ رح يرجع تقدّمك بهالقسم للصفر، بس الأسئلة يلي حليتها بتضل محسوبة من المجاني.',
                  'Restart «{name}» from the beginning? Your progress in this section goes back to zero; '
                  'questions you already took still count toward the free ones.'),
    'reset_yes': ('إي، من الأول', 'Yes, restart'),
    'reset_no': ('لا، رجوع', 'No, go back'),
    'reset_done': ('رجع «{name}» من الأول، وترتيب الأسئلة جديد.', '«{name}» starts over, in a new order.'),
    'finished': ('{e_trophy} <b>خلّصت «{name}»!</b>\nجاوبت صح على {right} من {answered} ({pct}%). فيك تبلّش من الأول أو تجرب قسم تاني.',
                 '{e_trophy} <b>You finished «{name}»!</b>\nYou got {right} of {answered} right ({pct}%). '
                 'Restart it or try another section.'),
    'paywall': ('<b>{e_lock} خلّصت الأسئلة المجانية</b>\n'
                'حليت {limit} سؤال مجاناً. لتفتح كل الأقسام ({total} سؤال) فعّل حسابك مرة وحدة:\n\n'
                '{e_star} ادفع {price} نجمة من جوّا تيليغرام، وبيتفعّل حسابك فوراً.\n'
                '{e_contact} أو تواصل مع المطوّر لتدفع بطريقة تانية، وهو بيفعّلك.',
                '<b>{e_lock} Free questions used</b>\n'
                'You took {limit} free questions. Unlock every section ({total} questions) once:\n\n'
                '{e_star} Pay {price} Stars inside Telegram and it unlocks right away.\n'
                '{e_contact} Or contact the developer to pay another way, and they will activate you.'),
    'buy': ('ادفع {price} نجمة', 'Pay {price} Stars'),
    'request': ('اطلب التفعيل من المطوّر', 'Ask the developer to activate'),
    'contact': ('تواصل مع المطوّر', 'Contact the developer'),
    'invoice_title': ('فتح اختبارات البرمجة', 'Unlock programming quizzes'),
    'invoice_desc': ('فتح دائم لكل الأقسام ({total} سؤال) مع حفظ تقدّمك.',
                     'Permanent access to every section ({total} questions), with your progress saved.'),
    'invoice_label': ('فتح كامل', 'Full unlock'),
    'already': ('حسابك مفعّل من قبل، ما في داعي تدفع.', 'Your account is already unlocked; no need to pay.'),
    'pay_mismatch': ('هالفاتورة قديمة. افتح الاختبارات واطلب فاتورة جديدة.', 'This invoice is out of date. Open the quizzes and request a new one.'),
    'paid': ('{e_check} <b>وصل الدفع، شكراً!</b>\nحسابك تفعّل، وكل الأسئلة صارت مفتوحة.',
             '{e_check} <b>Payment received, thank you!</b>\nYour account is unlocked and every question is open.'),
    'requested': ('{e_request} وصل طلبك للمطوّر. تواصل معه لتتفقوا عالدفع، وأول ما يفعّلك بيوصلك إشعار هون.',
                  '{e_request} Your request reached the developer. Contact them to arrange payment; '
                  'you will get a message here once you are activated.'),
    'requested_again': ('طلبك واصل من قبل. تواصل مع المطوّر مباشرة.', 'Your request was already sent. Contact the developer directly.'),
    'owner_request': ('{e_request} <b>طلب تفعيل</b>\n{who}\nحلّ {served} سؤال.',
                      '{e_request} <b>Activation request</b>\n{who}\nTook {served} questions.'),
    'owner_paid': ('{e_star} <b>دفع بالنجوم</b>\n{who}\nالمبلغ: {amount} نجمة', '{e_star} <b>Stars payment</b>\n{who}\nAmount: {amount} Stars'),
    'activate_btn': ('فعّل', 'Activate'),
    'activated_owner': ('{e_check} تفعّل الحساب {uid}.', '{e_check} Account {uid} is activated.'),
    'deactivated_owner': ('انلغى تفعيل الحساب {uid}.', 'Account {uid} is no longer activated.'),
    'not_active': ('الحساب {uid} مو مفعّل أصلاً.', 'Account {uid} was not activated.'),
    'activated_user': ('{e_check} <b>تفعّل حسابك!</b>\nكل أسئلة البرمجة صارت مفتوحة. بالتوفيق!',
                       '{e_check} <b>Your account is unlocked!</b>\nEvery programming question is open now. Good luck!'),
    'activate_usage': ('اكتب الأمر مع رقم الحساب، مثلاً:\n/activate 123456789', 'Send the command with the account id, e.g.\n/activate 123456789'),
    'deactivate_usage': ('اكتب الأمر مع رقم الحساب، مثلاً:\n/deactivate 123456789', 'Send the command with the account id, e.g.\n/deactivate 123456789'),
    'stats': ('<b>{e_stats} إحصائيات البوت</b>\n\n'
              '{e_users} <b>كل الزوار:</b> {total}\n'
              '🟢 <b>نشطين اليوم:</b> {today}\n'
              '📅 <b>نشطين آخر 7 أيام:</b> {week}\n'
              '{e_new} <b>جداد اليوم:</b> {new_today}\n'
              '{e_new} <b>جداد آخر 7 أيام:</b> {new_week}\n\n'
              '{e_bank} <b>بلّشوا الاختبارات:</b> {players}\n'
              '📝 <b>أسئلة انبعتت:</b> {served}\n'
              '{e_star} <b>حسابات مفعّلة:</b> {premium} (نجوم {by_stars}، يدوي {by_hand})\n'
              '💰 <b>نجوم وصلت:</b> {stars}',
              '<b>{e_stats} Bot statistics</b>\n\n'
              '{e_users} <b>All visitors:</b> {total}\n'
              '🟢 <b>Active today:</b> {today}\n'
              '📅 <b>Active in the last 7 days:</b> {week}\n'
              '{e_new} <b>New today:</b> {new_today}\n'
              '{e_new} <b>New in the last 7 days:</b> {new_week}\n\n'
              '{e_bank} <b>Started the quizzes:</b> {players}\n'
              '📝 <b>Questions sent:</b> {served}\n'
              '{e_star} <b>Unlocked accounts:</b> {premium} (Stars {by_stars}, manual {by_hand})\n'
              '💰 <b>Stars received:</b> {stars}'),
    'refresh': ('تحديث', 'Refresh'),
    'denied': ('هالزر لصاحب البوت بس.', 'This control is for the bot owner only.'),
    'paysupport': ('للمساعدة بالدفع أو لطلب استرجاع، تواصل مع المطوّر: {contact}\nاكتبله رقم حسابك {uid} وتاريخ الدفع.',
                   'For payment help or a refund request, contact the developer: {contact}\nInclude your account id {uid} and the payment date.'),
    'terms': ('<b>شروط الاستخدام</b>\n'
              '• أول {limit} سؤال مجانية.\n'
              '• الدفع ({price} نجمة) بيفتح كل أسئلة البرمجة لحسابك بشكل دائم، وما في اشتراك ولا دفع متكرر.\n'
              '• الأسئلة للتعلّم والتدريب، ومو شهادة رسمية.\n'
              '• لأي مشكلة بالدفع استعمل /paysupport.',
              '<b>Terms</b>\n'
              '• The first {limit} questions are free.\n'
              '• Paying ({price} Stars) permanently unlocks every programming question for your account; '
              'there is no subscription or repeat charge.\n'
              '• The questions are for learning and practice, not an official certificate.\n'
              '• For any payment problem use /paysupport.'),
    'emoji_test_bad': ('⚠️ تيليغرام رفض الإيموجي البريميوم: {error}\nلازم الحساب اللي عامل البوت بـ @BotFather يكون مشترك بـ Telegram Premium. ما حفظت شي.',
                       '⚠️ Telegram refused the premium emoji: {error}\nThe account that created the bot in @BotFather needs Telegram Premium. Nothing was saved.'),
    'emoji_saved': ('{e_check} <b>حفظت {count} إيموجي بريميوم</b>، وصار البوت يستعملهن بكل الرسائل والأزرار والاختبارات:\n{saved}\n\n{missing}\n\n'
                    'لتضل محفوظة حتى لو انمسحت بيانات الاستضافة، حط هالسطر بإعداداتها:\n<code>EMOJI_MAP={line}</code>',
                    '{e_check} <b>Saved {count} premium emoji</b>. The bot now uses them in every message, button and quiz:\n{saved}\n\n{missing}\n\n'
                    'To keep them if the hosting data is reset, add this line to its settings:\n<code>EMOJI_MAP={line}</code>'),
    'emoji_missing': ('<b>لسا عادية ({count}):</b> {list}\nابعت /emoji مع النسخة البريميوم منهن.',
                      '<b>Still ordinary ({count}):</b> {list}\nSend /emoji with premium versions of them.'),
    'emoji_all': ('🎉 كل إيموجي بالبوت صار إله نسخة بريميوم.', '🎉 Every emoji in the bot has a premium version now.'),
    'emoji_status': ('<b>{e_star} الإيموجي البريميوم</b>\nمفعّل: {count} من {total} إيموجي بيستعملهن البوت.\n\n{missing}\n\n'
                     'ابعت <code>/emoji</code> ومعه إيموجي بريميوم من حساب صاحب البوت (لازم يكون Premium). كل واحد بيحلّ محل '
                     'الإيموجي العادي اللي بيشبهه بكل البوت. أو ابعت <code>/emoji</code> ومعه رابط حزمة إيموجي '
                     '(https://t.me/addemoji/...) وأنا بختار منها لحالي. <code>/emoji reset</code> بيرجّعهن عاديين.',
                     '<b>{e_star} Premium emoji</b>\nSet: {count} of the {total} emoji the bot uses.\n\n{missing}\n\n'
                     'Send <code>/emoji</code> with premium emoji from the bot owner\'s account (it needs Premium). Each one replaces '
                     'the matching ordinary emoji everywhere in the bot. Or send <code>/emoji</code> with an emoji pack link '
                     '(https://t.me/addemoji/...) and the bot picks from it. <code>/emoji reset</code> turns them back to ordinary.'),
    'emoji_pack_bad': ('⚠️ ما قدرت جيب حزمة الإيموجي «{name}»: {error}\nتأكد من الرابط، لازم يكون متل https://t.me/addemoji/اسم_الحزمة',
                       '⚠️ Could not get the emoji pack "{name}": {error}\nCheck the link; it should look like https://t.me/addemoji/pack_name'),
    'emoji_pack_none': ('الحزمة «{name}» فيها {count} إيموجي، بس ولا واحد منهن بيقابل إيموجي بيستعمله البوت. جرّب حزمة تانية.',
                        'The pack "{name}" has {count} emoji, but none of them stands for an emoji the bot uses. Try another pack.'),
    'emoji_reset': ('رجّعت الإيموجي لعادية، إلا اللي بإعدادات الاستضافة (EMOJI_MAP وEMOJI_*).',
                    'Emoji are ordinary again, except those in the hosting settings (EMOJI_MAP and EMOJI_*).'),
    'stats_more': ('تفاصيل الاختبارات', 'Quiz details'),
    'stats_bank': ('<b>{e_chart} تفاصيل الاختبارات</b>\n\n{sections}\n\n<b>حسب الصعوبة:</b>\n{levels}\n\n'
                   '✍️ <b>أجوبة:</b> {answered}، صح {pct}%\n'
                   '{e_users} <b>معدّل الأجوبة لكل طالب:</b> {avg}\n'
                   '{e_lock} <b>وصلوا لآخر سؤال مجاني:</b> {limit}\n'
                   '{e_star} <b>منهم فعّلوا:</b> {converted}\n'
                   '{e_request} <b>طلبوا تفعيل يدوي:</b> {requests}',
                   '<b>{e_chart} Quiz details</b>\n\n{sections}\n\n<b>By difficulty:</b>\n{levels}\n\n'
                   '✍️ <b>Answers:</b> {answered}, {pct}% right\n'
                   '{e_users} <b>Average answers per student:</b> {avg}\n'
                   '{e_lock} <b>Reached the last free question:</b> {limit}\n'
                   '{e_star} <b>Of them unlocked:</b> {converted}\n'
                   '{e_request} <b>Asked for manual activation:</b> {requests}'),
    'stats_section': ('{icon} <b>{name}:</b> {started} طالب، {served} سؤال، صح {pct}%',
                      '{icon} <b>{name}:</b> {started} students, {served} questions, {pct}% right'),
    'stats_level': ('{icon} {name}: {answered} جواب، صح {pct}%', '{icon} {name}: {answered} answers, {pct}% right'),
}


class BankSettings:
    def __init__(self, price=DEFAULT_STARS_PRICE, contact='https://t.me/Ahmad_Alhariri', emoji=None, extra=None):
        self.price = price
        self.contact = contact
        self.emoji = {k: v for k, v in (emoji or {}).items() if k in FALLBACK and v}
        self.extra = dict(extra or {})  # EMOJI_MAP: ordinary emoji -> premium id

    def premium_ids(self):
        """Ordinary emoji -> premium id from the settings (EMOJI_<NAME> and EMOJI_MAP)."""
        return {**{FALLBACK[k]: v for k, v in self.emoji.items()}, **self.extra}

    @classmethod
    def from_env(cls, env, contact):
        raw = (env.get('STARS_PRICE') or '').strip()
        if raw and not re.fullmatch(r'[1-9][0-9]{0,4}', raw):
            raise ValueError('STARS_PRICE must be a whole number of Stars, 1 to 99999')
        link = (env.get('PAY_CONTACT') or '').strip() or contact
        if not link.startswith('https://'):
            raise ValueError('PAY_CONTACT must be an https:// link, e.g. https://t.me/your_username')
        emoji = {}
        for key in FALLBACK:
            value = (env.get(f'EMOJI_{key.upper()}') or '').strip()
            if value:
                if not re.fullmatch(r'[0-9]{5,25}', value):
                    raise ValueError(f'EMOJI_{key.upper()} must be a custom emoji id (digits only)')
                emoji[key] = value
        return cls(int(raw) if raw else DEFAULT_STARS_PRICE, link, emoji, parse_map(env.get('EMOJI_MAP')))

    def e(self, key):
        """Emoji for message text. It turns premium on the way out (premium_emoji.PremiumEmoji)."""
        return FALLBACK[key]

    def button(self, key, text, data, style=None):
        """A colored button that starts with its emoji; a premium id for that emoji makes it the button's icon."""
        args = dict(style=style)
        if key:
            text = f'{FALLBACK[key]} {text}'
        if data.startswith('https://'):
            return InlineKeyboardButton(text=text, url=data, **args)
        return InlineKeyboardButton(text=text, callback_data=data, **args)

    def emojis(self):
        return {f'e_{k}': self.e(k) for k in FALLBACK}


def plain_html(text):
    return re.sub(r'<tg-emoji emoji-id="[0-9]+">(.*?)</tg-emoji>', r'\1', text)


async def send_fancy(bot, chat_id, text, markup, settings=None, parse_mode='HTML'):
    """Send an HTML message without a link preview (premium emoji are added on the way out)."""
    return await bot.send_message(chat_id, text, reply_markup=markup, parse_mode=parse_mode,
                                  link_preview_options={'is_disabled': True})


def load_bank(folder=BANK_DIR):
    bank = {}
    for section in SECTIONS:
        path = Path(folder) / f'{section}.json'
        bank[section] = json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
    return bank


def make_order(items, rng=None):
    """Question order for one user: a mixed first block (FREE_MIX, shuffled), then the rest from easy to expert,
    shuffled within each level. Returns indexes into items."""
    rng = rng or random.Random()
    by = {lv: [i for i, q in enumerate(items) if q['level'] == lv] for lv in LEVELS}
    for ids in by.values():
        rng.shuffle(ids)
    first = []
    for lv, n in FREE_MIX.items():
        first += by[lv][:n]
        by[lv] = by[lv][n:]
    rng.shuffle(first)
    return first + [i for lv in LEVELS for i in by[lv]]


def header(section, n, total, level, language):
    name = SECTIONS[section][language == 'en']
    return f'{name} · {n}/{total} · {LEVEL_ICON[level]} {LEVEL_NAME[level][language == "en"]}'


def user_label(u):
    name = html.escape(' '.join(x for x in (u.first_name, u.last_name) if x) or '-')
    handle = f' @{html.escape(u.username)}' if u.username else ''
    return f'{name}{handle} · <code>{u.id}</code>'


class Visitors(BaseMiddleware):
    """Counts private visitors: first and last day seen. Saves at most once a day per person."""

    def __init__(self, store, today):
        self.store, self.today = store, today

    async def __call__(self, handler, event, data):
        chat = getattr(event, 'chat', None) or getattr(getattr(event, 'message', None), 'chat', None)
        who = getattr(event, 'from_user', None)
        if chat is not None and chat.type == 'private' and who is not None and not who.is_bot and who.id != TG_ANON:
            day = self.today()
            seen = self.store.data['visitors'].setdefault(str(who.id), {'first': day, 'last': ''})
            if seen['last'] != day:
                seen['last'] = day
                self.store.save()
        return await handler(event, data)


def visitor_stats(visitors, today):
    day = date.fromisoformat(today)
    week = (day - timedelta(days=6)).isoformat()
    rows = visitors.values()
    return dict(total=len(visitors), today=sum(v['last'] == today for v in rows),
                week=sum(v['last'] >= week for v in rows), new_today=sum(v['first'] == today for v in rows),
                new_week=sum(v['first'] >= week for v in rows))


def setup_bank(dp, store, owner_ids, settings=None, clock=None, zone=None, bank=None):
    """Attach the quiz bank to the dispatcher. Returns the router (include it before the private router)."""
    settings = settings or BankSettings()
    bank = bank if bank is not None else load_bank()
    total_all = sum(len(v) for v in bank.values())
    zone = zone or ZoneInfo('Asia/Damascus')
    clock = clock or (lambda: datetime.now().timestamp())
    for key in ('visitors', 'bank', 'bank_polls', 'premium', 'payments', 'pay_requests', 'emoji_map'):
        store.data.setdefault(key, {} if key != 'payments' else [])
    emoji_map = EmojiMap(settings.premium_ids(), store)
    router = Router(name='bank')
    router.message.filter(F.chat.type == 'private')
    router.callback_query.filter(F.message.chat.type == 'private')

    def today():
        return datetime.fromtimestamp(clock(), zone).date().isoformat()

    visitors = Visitors(store, today)
    dp.message.outer_middleware(visitors)
    dp.callback_query.outer_middleware(visitors)

    def lang(user):
        return store.data['language'].get(str(user), 'ar')

    def say(user, key, **args):
        return TEXT[key][lang(user) == 'en'].format(**settings.emojis(), **args)

    def unlocked(user):
        return user in owner_ids or str(user) in store.data['premium']

    def profile(user):
        return store.data['bank'].setdefault(str(user), {'served': 0, 'sections': {}})

    def progress(user, section):
        p = profile(user)['sections'].get(section)
        if p is None or len(p['order']) != len(bank[section]):
            p = dict(order=make_order(bank[section]), pos=0, levels={lv: [0, 0] for lv in LEVELS})
            profile(user)['sections'][section] = p
        return p

    def pct(right, answered):
        return round(100 * right / answered) if answered else 0

    def totals(user):
        right = answered = 0
        for p in profile(user)['sections'].values():
            for a, r in p['levels'].values():
                answered += a
                right += r
        return right, answered

    def back_rows(user):
        return [settings.button('sections', say(user, 'sections'), 'bank'),
                settings.button('back', say(user, 'back_menu'), 'menu')]

    # ----- screens -----

    def home_view(user):
        right, answered = totals(user)
        served = profile(user)['served']
        if user in owner_ids:
            access = say(user, 'owner_free')
        elif unlocked(user):
            access = say(user, 'unlocked')
        else:
            access = say(user, 'free_left', left=max(0, FREE_LIMIT - served), limit=FREE_LIMIT)
        text = say(user, 'home', done=served, right=right, pct=pct(right, answered), access=access)
        rows = []
        for section in SECTIONS:
            p = profile(user)['sections'].get(section)
            name = SECTIONS[section][lang(user) == 'en']
            rows.append([settings.button(section, f'{name} · {p["pos"] if p else 0}/{len(bank[section])}',
                                         f'bs:{section}', 'primary')])
        rows.append([settings.button('back', say(user, 'back_menu'), 'menu')])
        return text, InlineKeyboardMarkup(inline_keyboard=rows)

    def section_view(user, section):
        p = progress(user, section)
        en = lang(user) == 'en'
        items = bank[section]
        right = sum(r for _, r in p['levels'].values())
        answered = sum(a for a, _ in p['levels'].values())
        levels = '\n'.join(say(user, 'level_line', icon=LEVEL_ICON[lv], name=LEVEL_NAME[lv][en], right=r, answered=a)
                           for lv, (a, r) in p['levels'].items())
        if p['pos'] < len(items):
            lv = items[p['order'][p['pos']]]['level']
            nxt = say(user, 'next_level', icon=LEVEL_ICON[lv], name=LEVEL_NAME[lv][en])
        else:
            nxt = say(user, 'section_done')
        text = say(user, 'section', icon=settings.e(section), name=SECTIONS[section][en], pos=p['pos'], total=len(items),
                   right=right, answered=answered, pct=pct(right, answered), levels=levels, next=nxt)
        rows = []
        if p['pos'] < len(items):
            rows.append([settings.button('start', say(user, 'resume' if p['pos'] else 'begin'), f'bq:{section}', 'success')])
        if p['pos']:
            rows.append([settings.button('restart', say(user, 'restart'), f'br:{section}', 'danger')])
        rows.append(back_rows(user))
        return text, InlineKeyboardMarkup(inline_keyboard=rows)

    def paywall_view(user):
        text = say(user, 'paywall', limit=FREE_LIMIT, total=total_all, price=settings.price)
        rows = [[settings.button('star', say(user, 'buy', price=settings.price), 'buy', 'success')],
                [settings.button('request', say(user, 'request'), 'payreq', 'primary')],
                [settings.button('contact', say(user, 'contact'), settings.contact)],
                back_rows(user)]
        return text, InlineKeyboardMarkup(inline_keyboard=rows)

    async def show(bot, user, view):
        text, markup = view
        await send_fancy(bot, user, text, markup, settings)

    async def serve(bot, user, section):
        items = bank[section]
        p = progress(user, section)
        if p['pos'] >= len(items):
            right = sum(r for _, r in p['levels'].values())
            answered = sum(a for a, _ in p['levels'].values())
            name = SECTIONS[section][lang(user) == 'en']
            rows = [[settings.button('restart', say(user, 'restart'), f'br:{section}', 'danger')], back_rows(user)]
            await send_fancy(bot, user, say(user, 'finished', name=name, right=right, answered=answered,
                                            pct=pct(right, answered)), InlineKeyboardMarkup(inline_keyboard=rows), settings)
            return
        if not unlocked(user) and profile(user)['served'] >= FREE_LIMIT:
            await show(bot, user, paywall_view(user))
            return
        q = items[p['order'][p['pos']]]
        if q.get('code'):
            await bot.send_message(user, code_html(q['code'], q.get('lang', '')), parse_mode='HTML')
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [settings.button('next', say(user, 'next'), f'bq:{section}', 'success')], back_rows(user)])
        poll = dict(chat_id=user, type='quiz', is_anonymous=False,
                    question=header(section, p['pos'] + 1, len(items), q['level'], lang(user)) + '\n\n' + q['question'],
                    options=[{'text': x} for x in q['options']], correct_option_ids=[q['correct']],
                    explanation=q['explanation'] or None, reply_markup=markup)
        sent = await bot.send_poll(**poll)
        p['pos'] += 1
        profile(user)['served'] += 1
        polls = store.data['bank_polls']
        if sent.poll is not None:
            polls[sent.poll.id] = [user, section, q['id'], q['level'], q['correct']]
            while len(polls) > KEEP_POLLS:
                polls.pop(next(iter(polls)))
        store.save()

    async def notify(bot, key, markup=None, **args):
        for owner in owner_ids:
            with suppress(TelegramAPIError, OSError):
                await send_fancy(bot, owner, say(owner, key, **args), markup, settings)

    async def activate(bot, user, by):
        store.data['premium'][str(user)] = dict(via='manual', by=by, on=today())
        store.save()
        with suppress(TelegramAPIError, OSError):
            await send_fancy(bot, user, say(user, 'activated_user'),
                             InlineKeyboardMarkup(inline_keyboard=[[settings.button('bank', say(user, 'menu_bank'), 'bank', 'success')]]),
                             settings)

    # ----- handlers -----

    BANK_DATA = {'bank', 'stats', 'buy', 'payreq'}

    @router.callback_query(F.data.func(lambda d: d in BANK_DATA or (d or '').startswith(('bs:', 'bq:', 'br:', 'bry:', 'act:', 'stats:'))))
    async def bank_callback(cb, bot: Bot):
        user, data = cb.from_user.id, cb.data
        kind, _, arg = data.partition(':')
        if kind in ('stats', 'act') and user not in owner_ids:
            await cb.answer(say(user, 'denied'), show_alert=True)
            return
        if kind in ('bs', 'bq', 'br', 'bry') and arg not in SECTIONS:
            await cb.answer()
            return
        await cb.answer()
        if kind == 'bank':
            await show(bot, user, home_view(user))
        elif kind == 'bs':
            await show(bot, user, section_view(user, arg))
        elif kind == 'bq':
            await serve(bot, user, arg)
        elif kind == 'br':
            name = SECTIONS[arg][lang(user) == 'en']
            rows = [[settings.button('restart', say(user, 'reset_yes'), f'bry:{arg}', 'danger'),
                     settings.button(None, say(user, 'reset_no'), f'bs:{arg}')]]
            await send_fancy(bot, user, say(user, 'reset_ask', name=html.escape(name)),
                             InlineKeyboardMarkup(inline_keyboard=rows), settings)
        elif kind == 'bry':
            profile(user)['sections'].pop(arg, None)
            progress(user, arg)
            store.save()
            name = SECTIONS[arg][lang(user) == 'en']
            text, markup = section_view(user, arg)
            await send_fancy(bot, user, say(user, 'reset_done', name=html.escape(name)) + '\n\n' + text, markup, settings)
        elif kind == 'buy':
            if unlocked(user):
                await send_fancy(bot, user, say(user, 'already'), InlineKeyboardMarkup(inline_keyboard=[back_rows(user)]), settings)
                return
            await bot.send_invoice(user, title=say(user, 'invoice_title'), description=say(user, 'invoice_desc', total=total_all),
                                   payload=f'unlock:{user}:{settings.price}', currency='XTR',
                                   prices=[LabeledPrice(label=say(user, 'invoice_label'), amount=settings.price)])
        elif kind == 'payreq':
            requests = store.data['pay_requests']
            markup = InlineKeyboardMarkup(inline_keyboard=[[settings.button('contact', say(user, 'contact'), settings.contact)],
                                                           back_rows(user)])
            if requests.get(str(user)) == today():
                await send_fancy(bot, user, say(user, 'requested_again'), markup, settings)
                return
            requests[str(user)] = today()
            store.save()
            owner_keys = InlineKeyboardMarkup(inline_keyboard=[[settings.button('check', say(user, 'activate_btn'),
                                                                                f'act:{user}', 'success')]])
            await notify(bot, 'owner_request', owner_keys, who=user_label(cb.from_user), served=profile(user)['served'])
            await send_fancy(bot, user, say(user, 'requested'), markup, settings)
        elif kind == 'act':
            if not re.fullmatch(r'[1-9][0-9]{0,19}', arg):
                return
            await activate(bot, int(arg), user)
            await send_fancy(bot, user, say(user, 'activated_owner', uid=arg), None, settings)
        elif kind == 'stats':
            await show(bot, user, bank_stats_view(user) if arg == 'bank' else stats_view(user))

    def stats_view(user):
        s = visitor_stats(store.data['visitors'], today())
        premium = store.data['premium'].values()
        text = say(user, 'stats', **s, players=len(store.data['bank']),
                   served=sum(p['served'] for p in store.data['bank'].values()),
                   premium=len(store.data['premium']), by_stars=sum(p.get('via') == 'stars' for p in premium),
                   by_hand=sum(p.get('via') == 'manual' for p in premium),
                   stars=sum(x.get('amount', 0) for x in store.data['payments']))
        rows = [[settings.button('chart', say(user, 'stats_more'), 'stats:bank', 'primary')],
                [settings.button('restart', say(user, 'refresh'), 'stats')],
                [settings.button('back', say(user, 'back_menu'), 'menu')]]
        return text, InlineKeyboardMarkup(inline_keyboard=rows)

    def bank_stats_view(user):
        """Owners: how the quiz bank is used, per section and per level, and how many reach the paywall."""
        en = lang(user) == 'en'
        people = store.data['bank']
        level_sum = {lv: [0, 0] for lv in LEVELS}
        lines = []
        for section in SECTIONS:
            started = served = 0
            answered = right = 0
            for p in people.values():
                sp = p['sections'].get(section)
                if not sp or not sp.get('pos'):
                    continue
                started += 1
                served += sp['pos']
                for lv, (a, r) in sp['levels'].items():
                    answered += a
                    right += r
                    if lv in level_sum:
                        level_sum[lv][0] += a
                        level_sum[lv][1] += r
            lines.append(say(user, 'stats_section', icon=settings.e(section), name=SECTIONS[section][en],
                             started=started, served=served, pct=pct(right, answered)))
        levels = '\n'.join(say(user, 'stats_level', icon=LEVEL_ICON[lv], name=LEVEL_NAME[lv][en],
                                answered=a, pct=pct(r, a)) for lv, (a, r) in level_sum.items())
        answered = sum(a for a, _ in level_sum.values())
        right = sum(r for _, r in level_sum.values())
        reached = [uid for uid, p in people.items() if p['served'] >= FREE_LIMIT and int(uid) not in owner_ids]
        text = say(user, 'stats_bank', sections='\n'.join(lines), levels=levels, answered=answered,
                   pct=pct(right, answered), avg=round(answered / len(people), 1) if people else 0,
                   limit=len(reached), converted=sum(uid in store.data['premium'] for uid in reached),
                   requests=len(store.data['pay_requests']))
        rows = [[settings.button('restart', say(user, 'refresh'), 'stats:bank')],
                [settings.button('stats', say(user, 'menu_stats'), 'stats'),
                 settings.button('back', say(user, 'back_menu'), 'menu')]]
        return text, InlineKeyboardMarkup(inline_keyboard=rows)

    @router.pre_checkout_query()
    async def pre_checkout(query):
        user = query.from_user.id
        if query.invoice_payload != f'unlock:{user}:{settings.price}' or query.currency != 'XTR' \
                or query.total_amount != settings.price:
            await query.answer(ok=False, error_message=say(user, 'pay_mismatch'))
        elif unlocked(user):
            await query.answer(ok=False, error_message=say(user, 'already'))
        else:
            await query.answer(ok=True)

    @router.message(F.successful_payment)
    async def paid(message: Message, bot: Bot):
        pay = message.successful_payment
        user = message.from_user.id
        store.data['payments'].append(dict(user=user, amount=pay.total_amount, currency=pay.currency, on=today(),
                                           charge=pay.telegram_payment_charge_id))
        if pay.currency == 'XTR' and pay.invoice_payload.startswith(f'unlock:{user}:'):
            store.data['premium'][str(user)] = dict(via='stars', on=today(), charge=pay.telegram_payment_charge_id)
        store.save()
        await send_fancy(bot, user, say(user, 'paid'),
                         InlineKeyboardMarkup(inline_keyboard=[[settings.button('bank', say(user, 'menu_bank'), 'bank', 'success')]]),
                         settings)
        await notify(bot, 'owner_paid', who=user_label(message.from_user), amount=pay.total_amount)

    @router.message(Command('activate', 'deactivate'))
    async def activate_cmd(message: Message, bot: Bot, command: CommandObject):
        user = message.from_user.id
        if user not in owner_ids:
            return await bank_home(message, bot)
        arg = (command.args or '').strip()
        if not re.fullmatch(r'[1-9][0-9]{0,19}', arg):
            await message.answer(say(user, f'{command.command}_usage'))
            return
        if command.command == 'activate':
            await activate(bot, int(arg), user)
            await send_fancy(bot, user, say(user, 'activated_owner', uid=arg), None, settings)
        elif store.data['premium'].pop(arg, None) is None:
            await message.answer(say(user, 'not_active', uid=arg))
        else:
            store.save()
            await message.answer(say(user, 'deactivated_owner', uid=arg))

    @router.message(Command('quiz', 'quizzes'))
    async def bank_home(message: Message, bot: Bot):
        await show(bot, message.from_user.id, home_view(message.from_user.id))

    @router.message(Command('stats'))
    async def stats_cmd(message: Message, bot: Bot):
        user = message.from_user.id
        if user in owner_ids:
            await show(bot, user, stats_view(user))
        else:
            await bank_home(message, bot)

    @router.message(Command('paysupport'))
    async def paysupport(message: Message):
        user = message.from_user.id
        await message.answer(say(user, 'paysupport', contact=settings.contact, uid=user),
                             link_preview_options={'is_disabled': True})

    @router.message(Command('terms'))
    async def terms(message: Message):
        user = message.from_user.id
        await message.answer(plain_html(say(user, 'terms', limit=FREE_LIMIT, price=settings.price)), parse_mode='HTML')

    def emoji_missing(user):
        table = emoji_map.table()
        missing = [x for x in used_emoji() if norm_emoji(x) not in table]
        if not missing:
            return say(user, 'emoji_all'), missing
        return say(user, 'emoji_missing', count=len(missing), list=' '.join(missing)), missing

    @router.message(Command('emoji'))
    async def emoji_cmd(message: Message, command: CommandObject):
        """Owners send /emoji with premium emoji: each replaces the matching ordinary emoji everywhere."""
        user = message.from_user.id
        if user not in owner_ids:
            return await bank_home(message, message.bot)
        raw = message.text or ''
        found = []
        for e in message.entities or ():
            if e.type == 'custom_emoji' and e.custom_emoji_id not in [x[1] for x in found]:
                found.append((e.extract_from(raw), e.custom_emoji_id))
        arg = (command.args or '').strip()
        pack = PACK_RE.fullmatch(arg) if arg and arg.lower() != 'reset' and not found else None
        if pack:
            name = pack.group(1)
            try:
                stickers = (await message.bot.get_sticker_set(name)).stickers
            except TelegramBadRequest as error:
                return await message.answer(say(user, 'emoji_pack_bad', name=name, error=error.message))
            wanted = {norm_emoji(x): x for x in used_emoji()}
            taken = set()
            for s in stickers:
                key = norm_emoji(s.emoji or '')
                if s.custom_emoji_id and key in wanted and key not in taken:
                    taken.add(key)
                    found.append((wanted[key], s.custom_emoji_id))
            if not found:
                return await message.answer(say(user, 'emoji_pack_none', name=name, count=len(stickers)))
        if not found:
            if arg.lower() == 'reset':
                emoji_map.forget()
                return await message.answer(say(user, 'emoji_reset'))
            note, _ = emoji_missing(user)
            total = len(used_emoji())
            await message.answer(say(user, 'emoji_status', count=total - len(_), total=total, missing=note),
                                 parse_mode='HTML')
            return
        test = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
            text='Premium', callback_data='bank', icon_custom_emoji_id=found[0][1], style='success')]])
        try:
            await message.answer('🧪', reply_markup=test)
        except TelegramBadRequest as error:
            await message.answer(say(user, 'emoji_test_bad', error=error.message))
            return
        emoji_map.remember(found)
        saved = ' '.join(html.escape(ch) for ch, _ in found)
        line = ','.join(f'{norm_emoji(k)}:{v}' for k, v in emoji_map.saved.items())
        note, _ = emoji_missing(user)
        await message.answer(say(user, 'emoji_saved', count=len(found), saved=saved, missing=note, line=html.escape(line)),
                             parse_mode='HTML')

    @dp.poll_answer()
    async def answered(answer):
        entry = store.data['bank_polls'].pop(answer.poll_id, None)
        if entry is None or answer.user is None or answer.user.id != entry[0] or not answer.option_ids:
            return
        user, section, _qid, level, correct = entry
        p = profile(user)['sections'].get(section)
        if p is not None:
            stats = p['levels'][level]
            stats[0] += 1
            stats[1] += int(answer.option_ids[0] == correct)
        store.save()

    def menu_rows(user):
        """Rows for the main menu: the quizzes for everyone, statistics for owners."""
        rows = [[settings.button('bank', say(user, 'menu_bank'), 'bank', 'success')]]
        if user in owner_ids:
            rows.append([settings.button('stats', say(user, 'menu_stats'), 'stats', 'primary')])
        return rows

    router.menu_rows = menu_rows
    router.settings = settings
    router.emoji_map = emoji_map
    return router
