"""Offline tests for the programming quiz bank: the question files, the order of questions, progress, the paid unlock
(Stars and manual), visitor statistics, premium emoji fallback, and that group members never get an answer.
Run from the project folder: python -m unittest discover -s tests -v   (no token, no network)."""
import asyncio
import html
import sys
import unittest
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import (AnswerCallbackQuery, AnswerPreCheckoutQuery, GetStickerSet, GetWebhookInfo, SendInvoice, SendMessage,
                             SendPoll)
from aiogram.types import (Chat, Message, MessageEntity, Poll, PollAnswer, PreCheckoutQuery, Sticker, StickerSet, SuccessfulPayment,
                           WebhookInfo)

import bot as B
import premium_emoji as PE
import quiz_bank as QB
from quiz_ai import text_units
from quiz_schedule import code_html
from test_updates import BOTID, FORUM, GROUP, OWNER, STRANGER, ZONE, FakeSession, Harness, now_utc, user

BANK = QB.load_bank()
OTHER = 333


class PollSession(FakeSession):
    """Polls come back with an id, like Telegram's, so answers can be matched; the webhook check is answerable."""

    def __init__(self):
        super().__init__()
        self.webhook = ''
        self.packs = {}

    async def make_request(self, bot, method, timeout=None):
        result = await super().make_request(bot, method, timeout)
        if isinstance(method, SendPoll):
            poll = Poll.model_construct(id=f'poll{len(self.calls)}', question=method.question)
            return result.model_copy(update={'poll': poll})
        if isinstance(method, GetStickerSet):
            if method.name not in self.packs:
                raise TelegramBadRequest(method, 'Bad Request: STICKERSET_INVALID')
            stickers = [Sticker.model_construct(emoji=e, custom_emoji_id=i) for e, i in self.packs[method.name]]
            return StickerSet.model_construct(name=method.name, stickers=stickers)
        if isinstance(method, GetWebhookInfo):
            return WebhookInfo(url=self.webhook, has_custom_certificate=False, pending_update_count=0)
        return result


class BankHarness(Harness):
    def __init__(self, bank=None, settings=None, day=(2030, 5, 10)):
        super().__init__()
        self.session = PollSession()
        self.bot = self.bot.__class__('123:' + 'A' * 35, session=self.session)
        self.day = list(day)
        clock = lambda: datetime(*self.day, 9, 0, tzinfo=ZONE).timestamp()
        self.dp = B.build_dispatcher({OWNER}, self.store, None, ZONE, asyncio.Lock(), clock=clock,
                                     bot_username='quiz_bot', bank_settings=settings, bank=bank)
        self.session.middleware(PE.PremiumEmoji(self.dp['emoji_map']))

    def polls(self):
        return self.session.sent(SendPoll)

    async def answer(self, poll_id, option, uid=STRANGER):
        await self.feed(poll_answer=PollAnswer(poll_id=poll_id, user=user(uid), option_ids=[option],
                                                     option_persistent_ids=[str(option)]))

    async def group_text(self, text, uid=STRANGER):
        msg = Message(message_id=self.nid(), date=now_utc(), chat=Chat(id=GROUP, type='supergroup', title='G'),
                      from_user=user(uid), text=text)
        await self.feed(message=msg)

    async def private(self, uid=STRANGER, **kw):
        msg = Message(message_id=self.nid(), date=now_utc(), chat=Chat(id=uid, type='private'), from_user=user(uid), **kw)
        await self.feed(message=msg)


def tiny_bank():
    """A small bank with enough questions of each level for the free mix."""
    items = []
    for lv, n in (('easy', 12), ('medium', 22), ('hard', 12), ('expert', 12)):
        for i in range(n):
            items.append(dict(id=f'cpp-{len(items) + 1:03d}', level=lv, question=f'{lv} question {i}?',
                              options=['a', 'b', 'c', 'd'], correct=i % 4, explanation='because'))
    return {s: (items if s == 'cpp' else []) for s in QB.SECTIONS}


class QuestionFileTests(unittest.TestCase):
    """Every question must fit Telegram's quiz-poll limits and the graded mix the user asked for."""

    def test_counts_and_levels(self):
        for section in QB.SECTIONS:
            items = BANK[section]
            self.assertEqual(len(items), 150, section)
            self.assertEqual(Counter(q['level'] for q in items),
                             {'easy': 20, 'medium': 30, 'hard': 60, 'expert': 40}, section)
            self.assertEqual(len({q['id'] for q in items}), 150, section)
            self.assertEqual(len({(q['question'], q.get('code', '')) for q in items}), 150, f'{section}: duplicate question')

    def test_telegram_limits(self):
        for section, items in BANK.items():
            for q in items:
                with self.subTest(q['id']):
                    head = QB.header(section, 150, 150, q['level'], 'ar')
                    self.assertLessEqual(text_units(head + '\n\n' + q['question']), 300)
                    self.assertTrue(4 <= len(q['options']) <= 10)
                    self.assertEqual(len(set(q['options'])), len(q['options']))
                    for option in q['options']:
                        self.assertTrue(option.strip())
                        self.assertNotIn('\n', option)
                        self.assertLessEqual(text_units(option), 100)
                    self.assertIn(q['correct'], range(len(q['options'])))
                    self.assertTrue(q['explanation'])
                    self.assertLessEqual(text_units(q['explanation']), 200)
                    self.assertLessEqual(q['explanation'].count('\n'), 2)
                    if q.get('code'):
                        self.assertLessEqual(text_units(code_html(q['code'], q['lang'])), 4096)

    def test_right_answer_position_varies(self):
        for section, items in BANK.items():
            spots = Counter(q['correct'] for q in items)
            for pos in range(4):
                self.assertGreaterEqual(spots[pos], 20, f'{section}: answer {pos + 1} is rarely right')
            many = sum(len(q['options']) >= 5 for q in items)
            self.assertGreaterEqual(many, 90, f'{section}: most questions should have 5 or 6 options')


class OrderTests(unittest.TestCase):
    def test_free_block_is_mixed_then_graded(self):
        import random
        for section in QB.SECTIONS:
            items = BANK[section]
            order = QB.make_order(items, random.Random(7))
            self.assertEqual(sorted(order), list(range(len(items))))
            first = Counter(items[i]['level'] for i in order[:QB.FREE_LIMIT])
            self.assertEqual(first, QB.FREE_MIX)
            rest = [QB.LEVELS.index(items[i]['level']) for i in order[QB.FREE_LIMIT:]]
            self.assertEqual(rest, sorted(rest))

    def test_orders_differ_between_users(self):
        items = BANK['python']
        self.assertNotEqual(QB.make_order(items), QB.make_order(items))


class BankFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_menu_shows_quizzes_to_everyone_and_stats_to_owner(self):
        h = BankHarness()
        await h.text('hi', uid=STRANGER)
        self.assertEqual(h.buttons()[0], 'bank')
        self.assertNotIn('stats', h.buttons())
        await h.text('/start')
        self.assertEqual(h.buttons()[:2], ['bank', 'stats'])

    async def test_home_and_section(self):
        h = BankHarness()
        await h.press('bank', uid=STRANGER)
        self.assertIn('50', h.last_text())
        self.assertEqual(h.find('bs:'), [f'bs:{s}' for s in QB.SECTIONS])
        await h.press('bs:java', uid=STRANGER)
        self.assertIn('0/150', h.last_text())
        self.assertIn('bq:java', h.buttons())

    async def test_poll_progress_and_answers(self):
        h = BankHarness()
        await h.press('bq:cpp', uid=STRANGER)
        poll = h.polls()[-1]
        self.assertEqual(poll.type, 'quiz')
        self.assertFalse(poll.is_anonymous)
        self.assertTrue(poll.question.startswith('C++ · 1/150 · '))
        self.assertIn('bq:cpp', [b.callback_data for row in poll.reply_markup.inline_keyboard for b in row])
        p = h.store.data['bank'][str(STRANGER)]
        self.assertEqual((p['served'], p['sections']['cpp']['pos']), (1, 1))
        poll_id = f'poll{h.session.calls.index(poll) + 1}'
        right = poll.correct_option_ids[0]
        await h.answer(poll_id, right)
        levels = p['sections']['cpp']['levels']
        self.assertEqual(sum(r for _, r in levels.values()), 1)
        await h.answer(poll_id, right)  # a second answer to the same poll is ignored
        self.assertEqual(sum(a for a, _ in levels.values()), 1)
        await h.press('bq:cpp', uid=STRANGER)
        self.assertTrue(h.polls()[-1].question.startswith('C++ · 2/150'))

    async def test_code_goes_before_the_poll(self):
        h = BankHarness()
        coded = [i for i, q in enumerate(BANK['java']) if q.get('code')]
        await h.press('bs:java', uid=STRANGER)
        h.store.data['bank'][str(STRANGER)]['sections']['java']['order'][0] = coded[0]
        await h.press('bq:java', uid=STRANGER)
        code_msg = h.session.calls[-2]
        self.assertIsInstance(code_msg, SendMessage)
        self.assertTrue(code_msg.text.startswith('<pre><code class="language-java">'))

    async def test_free_limit_then_paywall_counts_all_sections(self):
        h = BankHarness()
        for i in range(QB.FREE_LIMIT):
            await h.press('bq:cpp' if i % 2 else 'bq:python', uid=STRANGER)
        self.assertEqual(len(h.polls()), QB.FREE_LIMIT)
        await h.press('bq:java', uid=STRANGER)
        self.assertEqual(len(h.polls()), QB.FREE_LIMIT)
        self.assertEqual(h.buttons()[:2], ['buy', 'payreq'])
        self.assertIn('🔒', h.last_text())

    async def test_owner_is_never_limited(self):
        h = BankHarness()
        h.store.data['bank'][str(OWNER)] = {'served': 500, 'sections': {}}
        await h.press('bq:cpp')
        self.assertEqual(len(h.polls()), 1)

    async def test_stars_payment_unlocks(self):
        h = BankHarness()
        h.store.data['bank'][str(STRANGER)] = {'served': QB.FREE_LIMIT, 'sections': {}}
        await h.press('buy', uid=STRANGER)
        invoice = h.session.sent(SendInvoice)[-1]
        self.assertEqual((invoice.currency, invoice.prices[0].amount), ('XTR', QB.DEFAULT_STARS_PRICE))
        self.assertEqual(invoice.payload, f'unlock:{STRANGER}:{QB.DEFAULT_STARS_PRICE}')

        async def checkout(amount, payload=invoice.payload):
            await h.feed(pre_checkout_query=PreCheckoutQuery(id=str(h.nid()), from_user=user(STRANGER), currency='XTR',
                                                             total_amount=amount, invoice_payload=payload))
            return h.session.sent(AnswerPreCheckoutQuery)[-1]

        self.assertFalse((await checkout(1)).ok)
        self.assertFalse((await checkout(QB.DEFAULT_STARS_PRICE, f'unlock:{OTHER}:100')).ok)
        self.assertTrue((await checkout(QB.DEFAULT_STARS_PRICE)).ok)
        pay = SuccessfulPayment(currency='XTR', total_amount=QB.DEFAULT_STARS_PRICE, invoice_payload=invoice.payload,
                                telegram_payment_charge_id='ch1', provider_payment_charge_id='')
        await h.private(successful_payment=pay)
        self.assertEqual(h.store.data['premium'][str(STRANGER)]['via'], 'stars')
        self.assertTrue(any(m.chat_id == OWNER and 'ch1' not in m.text for m in h.session.sent()))
        await h.press('bq:cpp', uid=STRANGER)
        self.assertEqual(len(h.polls()), 1)
        self.assertFalse((await checkout(QB.DEFAULT_STARS_PRICE)).ok)  # no second payment once unlocked

    async def test_manual_activation_request(self):
        h = BankHarness()
        h.store.data['bank'][str(STRANGER)] = {'served': QB.FREE_LIMIT, 'sections': {}}
        await h.press('payreq', uid=STRANGER)
        to_owner = [m for m in h.session.sent() if m.chat_id == OWNER]
        self.assertIn(str(STRANGER), to_owner[-1].text)
        self.assertEqual(to_owner[-1].reply_markup.inline_keyboard[0][0].callback_data, f'act:{STRANGER}')
        await h.press(f'act:{STRANGER}', uid=STRANGER)  # a student cannot activate anyone
        self.assertNotIn(str(STRANGER), h.store.data['premium'])
        await h.press(f'act:{STRANGER}')
        self.assertEqual(h.store.data['premium'][str(STRANGER)]['via'], 'manual')
        self.assertTrue(any(m.chat_id == STRANGER and '🎉' not in m.text and '✅' in m.text for m in h.session.sent()))

    async def test_activate_commands(self):
        h = BankHarness()
        await h.text(f'/activate {OTHER}')
        self.assertIn(str(OTHER), h.store.data['premium'])
        await h.text(f'/deactivate {OTHER}')
        self.assertNotIn(str(OTHER), h.store.data['premium'])
        await h.text('/activate abc')
        self.assertIn('/activate', h.last_text())
        await h.text(f'/activate {OTHER}', uid=STRANGER)  # not an owner: nothing changes
        self.assertNotIn(str(OTHER), h.store.data['premium'])

    async def test_section_end_and_restart(self):
        h = BankHarness(bank=tiny_bank())
        for _ in range(58):
            await h.press('bq:cpp')
        await h.press('bq:cpp')
        self.assertIn('🏆', h.last_text())
        self.assertEqual(len(h.polls()), 58)
        await h.press('br:cpp')
        self.assertIn('bry:cpp', h.buttons())
        await h.press('bry:cpp')
        self.assertEqual(h.store.data['bank'][str(OWNER)]['sections']['cpp']['pos'], 0)
        self.assertEqual(h.store.data['bank'][str(OWNER)]['served'], 58)  # restarting does not give free questions back

    async def test_visitor_stats_for_owner_only(self):
        h = BankHarness()
        await h.text('hi', uid=STRANGER)
        h.day = [2030, 5, 12]
        await h.text('hi', uid=OTHER)
        await h.text('again', uid=OTHER)
        await h.group_text('a group message', uid=444)  # groups are not visitors
        await h.press('stats', uid=STRANGER)
        self.assertTrue(h.session.sent(AnswerCallbackQuery)[-1].show_alert)
        await h.press('stats')
        s = QB.visitor_stats(h.store.data['visitors'], '2030-05-12')
        self.assertEqual(s, dict(total=3, today=3, week=3, new_today=2, new_week=3))  # pressing a button on the 12th counts as a visit
        self.assertIn('3', h.last_text())

    async def test_paysupport_and_terms(self):
        h = BankHarness()
        await h.text('/paysupport', uid=STRANGER)
        self.assertIn(str(STRANGER), h.last_text())
        await h.text('/terms', uid=STRANGER)
        self.assertIn('50', h.last_text())


ID1, ID2, ID3 = '5368324170671202286', '5368324170671202287', '5368324170671202288'


def custom(text, *pairs):
    """Entities for premium emoji inside text: pairs of (emoji, id)."""
    out = []
    for emoji, cid in pairs:
        start = text.index(emoji)
        out.append(MessageEntity(type='custom_emoji', offset=text_units(text[:start]), length=text_units(emoji),
                                 custom_emoji_id=cid))
    return out


class PremiumLookTests(unittest.IsolatedAsyncioTestCase):
    def test_settings_from_env(self):
        s = QB.BankSettings.from_env({'STARS_PRICE': '250', 'EMOJI_BANK': ID1, 'EMOJI_MAP': '⭐:' + ID2 + ', 📅 : ' + ID3},
                                     'https://t.me/x')
        self.assertEqual((s.price, s.contact), (250, 'https://t.me/x'))
        self.assertEqual(s.premium_ids(), {'🧠': ID1, '⭐': ID2, '📅': ID3})
        b = s.button('bank', 'Quizzes', 'bank', 'success')
        self.assertEqual((b.text, b.style, b.icon_custom_emoji_id), ('🧠 Quizzes', 'success', None))
        for bad in ({'STARS_PRICE': '0'}, {'STARS_PRICE': '1.5'}, {'EMOJI_BANK': 'abc'}, {'PAY_CONTACT': 'http://x'},
                    {'EMOJI_MAP': '⭐'}, {'EMOJI_MAP': ':123456'}):
            with self.assertRaises(ValueError):
                QB.BankSettings.from_env(bad, 'https://t.me/x')

    def test_every_emoji_in_the_bot_is_listed(self):
        used = PE.used_emoji()
        for emoji in ('🧠', '🟢', '🔴', '🏆', '📅', '✅', '⚠️'):
            self.assertIn(emoji, used)
        self.assertEqual(len(used), len({PE.norm(x) for x in used}))

    async def test_messages_and_buttons_turn_premium(self):
        h = BankHarness(settings=QB.BankSettings(emoji={'bank': ID1, 'cpp': ID2}))
        await h.press('bank', uid=STRANGER)
        sent = h.session.sent()[-1]
        self.assertIn(f'<tg-emoji emoji-id="{ID1}">🧠</tg-emoji>', sent.text)
        cpp = sent.reply_markup.inline_keyboard[0][0]
        self.assertEqual(cpp.icon_custom_emoji_id, ID2)
        self.assertTrue(cpp.text.startswith('C++'))
        java = sent.reply_markup.inline_keyboard[1][0]
        self.assertTrue(java.text.startswith('☕ '))  # no id for it: stays ordinary
        self.assertIsNone(java.icon_custom_emoji_id)

    async def test_plain_text_gets_entities_at_the_right_place(self):
        h = BankHarness()
        await h.private(uid=OWNER, text='/emoji 🧠 ✅', entities=custom('/emoji 🧠 ✅', ('🧠', ID1), ('✅', ID2)))
        await h.text('/start', uid=STRANGER)
        menu = h.session.sent()[-1]
        self.assertIsNone(menu.parse_mode)
        for e in menu.entities or ():
            self.assertEqual(e.type, 'custom_emoji')
        bank_button = menu.reply_markup.inline_keyboard[0][0]
        self.assertEqual(bank_button.icon_custom_emoji_id, ID1)
        text = 'a ✅ b 🧠'
        ents = PE.EmojiMap({'✅': ID2, '🧠': ID1}).entities(text)
        self.assertEqual([(e.offset, e.length, e.custom_emoji_id) for e in ents], [(2, 1, ID2), (6, 2, ID1)])

    def test_code_and_tags_are_left_alone(self):
        m = PE.EmojiMap({'🧠': ID1, '➡️': ID2})
        out = m.html('<b>🧠 hi</b> <pre><code>s = "🧠"</code></pre> ➡ <a href="x">➡️</a>')
        self.assertEqual(out.count('<tg-emoji'), 3)
        self.assertIn('<pre><code>s = "🧠"</code></pre>', out)
        self.assertEqual(m.html(out), out)  # already premium: unchanged

    async def test_polls_turn_premium(self):
        h = BankHarness()
        h.dp['emoji_map'].remember([('🟢', ID1), ('🟡', ID1), ('🟠', ID1), ('🔴', ID1), ('➡️', ID2)])
        await h.press('bq:cpp', uid=STRANGER)
        poll = h.polls()[-1]
        self.assertEqual(poll.question_entities[0].custom_emoji_id, ID1)
        self.assertEqual(poll.reply_markup.inline_keyboard[0][0].icon_custom_emoji_id, ID2)

    async def test_refused_premium_falls_back_and_is_logged(self):
        h = BankHarness(settings=QB.BankSettings(emoji={'bank': ID1}))
        h.session.fail[SendMessage] = [lambda m: TelegramBadRequest(m, 'custom emoji not allowed')]
        with self.assertLogs(level='WARNING') as logs:
            await h.press('bank', uid=STRANGER)
        self.assertIn('custom emoji not allowed', logs.output[0])
        sent = h.session.sent()[-1]
        self.assertNotIn('tg-emoji', sent.text)
        self.assertTrue(sent.reply_markup.inline_keyboard[0][0].text.startswith('💠 '))

    async def test_emoji_command_saves_and_reports(self):
        h = BankHarness()
        text = '/emoji 🧠 ⭐'
        await h.private(uid=OWNER, text=text, entities=custom(text, ('🧠', ID1), ('⭐', ID2)))
        probe, saved = h.session.sent()[-2:]
        self.assertEqual(probe.reply_markup.inline_keyboard[0][0].icon_custom_emoji_id, ID1)
        self.assertEqual(h.store.data['emoji_map'], {'🧠': ID1, '⭐': ID2})
        self.assertIn(f'EMOJI_MAP=🧠:{ID1},⭐:{ID2}', saved.text)
        self.assertIn('🔴', saved.text)  # still ordinary, listed
        await h.private(uid=OWNER, text='/emoji')
        self.assertIn('2 ', h.last_text())
        await h.private(uid=OWNER, text='/emoji reset')
        self.assertEqual(h.store.data['emoji_map'], {})
        await h.private(uid=STRANGER, text=text, entities=custom(text, ('🧠', ID1)))
        self.assertEqual(h.store.data['emoji_map'], {})  # not an owner

    async def test_emoji_command_refused_saves_nothing(self):
        h = BankHarness()
        h.session.fail[SendMessage] = [lambda m: TelegramBadRequest(m, 'Bad Request: custom emoji not available')]
        text = '/emoji ⭐'
        await h.private(uid=OWNER, text=text, entities=custom(text, ('⭐', ID1)))
        self.assertIn('custom emoji not available', h.last_text())
        self.assertEqual(h.store.data['emoji_map'], {})


class EmojiPackTests(unittest.IsolatedAsyncioTestCase):
    async def test_pack_link_maps_matching_emoji(self):
        h = BankHarness()
        h.session.packs['cool_pack'] = [('🧠', ID1), ('🧠', ID3), ('⭐️', ID2), ('🦄', '777')]
        await h.private(uid=OWNER, text='/emoji https://t.me/addemoji/cool_pack')
        self.assertEqual(h.store.data['emoji_map'], {'🧠': ID1, '⭐': ID2})
        self.assertIn(f'EMOJI_MAP=🧠:{ID1},⭐:{ID2}', h.last_text())
        await h.private(uid=OWNER, text='/emoji cool_pack')  # a bare name works too
        self.assertEqual(h.store.data['emoji_map'], {'🧠': ID1, '⭐': ID2})

    async def test_bad_or_useless_pack(self):
        h = BankHarness()
        await h.private(uid=OWNER, text='/emoji t.me/addemoji/missing')
        self.assertIn('STICKERSET_INVALID', h.last_text())
        h.session.packs['animals'] = [('🦄', '777')]
        await h.private(uid=OWNER, text='/emoji t.me/addemoji/animals')
        self.assertIn('animals', h.last_text())
        self.assertEqual(h.store.data['emoji_map'], {})

    async def test_pack_refused_saves_nothing(self):
        h = BankHarness()
        h.session.packs['p'] = [('🧠', ID1)]
        h.session.fail[SendMessage] = [lambda m: TelegramBadRequest(m, 'custom emoji not available')]
        await h.private(uid=OWNER, text='/emoji p')
        self.assertEqual(h.store.data['emoji_map'], {})


class BankStatsTests(unittest.IsolatedAsyncioTestCase):
    async def test_quiz_details_for_owner(self):
        h = BankHarness()
        await h.press('bq:cpp', uid=STRANGER)
        poll = h.polls()[-1]
        await h.answer(f'poll{h.session.calls.index(poll) + 1}', poll.correct_option_ids[0])
        await h.press('bq:cpp', uid=STRANGER)
        await h.press('bq:java', uid=OTHER)
        h.store.data['bank'][str(OTHER)]['served'] = QB.FREE_LIMIT
        h.store.data['premium'][str(OTHER)] = {'via': 'manual'}
        await h.press('stats')
        self.assertIn('stats:bank', h.buttons())
        await h.press('stats:bank', uid=STRANGER)
        self.assertNotIn('C++', h.last_text())
        await h.press('stats:bank')
        text = h.last_text()
        self.assertIn('C++:</b> 1 طالب، 2 سؤال، صح 100%', text)
        self.assertIn('Java:</b> 1 طالب، 1 سؤال، صح 0%', text)
        self.assertIn('أجوبة:</b> 1، صح 100%', text)
        self.assertIn('وصلوا لآخر سؤال مجاني:</b> 1', text)
        self.assertIn('منهم فعّلوا:</b> 1', text)


class GroupSilenceTests(unittest.IsolatedAsyncioTestCase):
    """The bot never answers ordinary group messages, from members or admins (a repeated message in a group
    came from another program on the same token, not from this bot)."""

    async def test_group_messages_get_no_reply(self):
        h = BankHarness()
        await h.member(GROUP, OWNER)
        before = len(h.session.calls)
        long_ad = '🎓 #training | #riyadh\n\nA company opens applications.\n\n<b>Majors:</b>\n• CS\n• IT'
        for uid in (STRANGER, OWNER):
            for text in (long_ad, 'hello', 'x = 5\nprint(x)', '/quiz', '/stats', '/terms'):
                await h.group_text(text, uid=uid)
        await h.feed(message=Message(message_id=h.nid(), date=now_utc(), chat=Chat(id=FORUM, type='supergroup', title='F'),
                                     from_user=user(STRANGER), text='in a topic', message_thread_id=5, is_topic_message=True))
        self.assertEqual(h.session.calls[before:], [])

    async def test_webhook_on_token_is_detected(self):
        h = BankHarness()
        self.assertIsNone(await B.webhook_elsewhere(h.bot))
        h.session.webhook = 'https://hooks.example.net/bot/123?secret=x'
        self.assertEqual(await B.webhook_elsewhere(h.bot), 'hooks.example.net')


if __name__ == '__main__':
    unittest.main()
