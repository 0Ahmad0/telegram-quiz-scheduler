"""Every way a quiz gets sent or scheduled, and what the owner sees afterwards.

Each send ends on the menu with a clear result line; refusals say why; typed mistakes are explained;
long or odd content never turns into strange messages. Offline: fake Telegram, fake AI.
Run from the project folder: python -m unittest discover -s tests -v
"""
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aiogram.exceptions import (TelegramBadRequest, TelegramForbiddenError, TelegramMigrateToChat,
                                TelegramNetworkError, TelegramRetryAfter)
from aiogram.methods import DeleteMessage, GetChat, SendMessage, SendPoll
from aiogram.types import Chat, Message, MessageEntity, PhotoSize

import bot as B
import quiz_ai as Q
import quiz_schedule as S
from test_updates import FORUM, GROUP, OWNER, STRANGER, FakeAI, Harness, now_utc, user

SUPER = -1001234567890  # a real-looking supergroup id, so a message link can be built
MENU = 'new'            # a callback every owner menu carries


def bad(text):
    return lambda method: TelegramBadRequest(method=method, message=f'Bad Request: {text}')


def forbidden(text):
    return lambda method: TelegramForbiddenError(method=method, message=f'Forbidden: {text}')


def private_texts(h):
    return [c.text for c in h.session.sent() if c.chat_id == OWNER]


def ends_on_menu(h):
    return MENU in h.buttons() and 'menu' not in h.buttons()  # the main menu itself, not a "back" button


async def send_now(h, chat=None, topic=None):
    await h.press(h.find('pub:')[0])
    choices = h.find('g:')
    await h.press([b for b in choices if b.endswith(f':{chat}')][0] if chat else choices[0])
    if topic is not None:
        await h.press([b for b in h.find('t:') if b.endswith(f':{topic}')][0])
    await h.press(h.find('confirm:')[0])


class PublishNowEndsOnMenu(unittest.IsolatedAsyncioTestCase):
    async def test_group_success_shows_result_and_menu(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await send_now(h)
        self.assertEqual(len(h.session.sent(SendPoll)), 1)
        self.assertTrue(ends_on_menu(h))
        self.assertTrue(h.last_text().startswith('نزل الكويز'))
        self.assertNotIn('شو بتعمل الأزرار', h.last_text())  # short menu after a result

    async def test_topic_success_has_link_to_the_post(self):
        h = Harness()
        h.session.chats[SUPER] = ('supergroup', 'Big', True)
        await h.member(SUPER, OWNER, forum=True)
        h.store.data['groups'][str(SUPER)]['topics']['77'] = 'Homework'
        await h.manual_quiz()
        await send_now(h, SUPER, 77)
        poll = h.session.sent(SendPoll)[0]
        self.assertEqual((poll.chat_id, poll.message_thread_id), (SUPER, 77))
        self.assertTrue(ends_on_menu(h))
        self.assertIn('Homework', h.last_text())
        markup = h.session.sent()[-1].reply_markup
        self.assertTrue(markup.inline_keyboard[0][0].url.startswith('https://t.me/c/1234567890/77/'))

    async def test_general_topic_of_a_forum(self):
        h = Harness()
        await h.member(FORUM, OWNER, forum=True)
        await h.manual_quiz()
        await send_now(h, FORUM, 0)
        self.assertIsNone(h.session.sent(SendPoll)[0].message_thread_id)
        self.assertTrue(ends_on_menu(h))

    async def test_no_state_left_after_send(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await send_now(h)
        await h.text('hello')  # nothing is waiting for text any more
        self.assertIn('اختار من القائمة', h.last_text())
        self.assertEqual(len(h.session.sent(SendPoll)), 1)


class PublishRefusals(unittest.IsolatedAsyncioTestCase):
    async def refused(self, h, error, topic=None):
        h.session.fail[SendPoll] = [error]
        await h.manual_quiz()
        await send_now(h, FORUM if topic else None, topic)
        self.assertTrue(ends_on_menu(h))
        return h.last_text()

    async def test_topic_deleted(self):
        h = Harness()
        await h.member(FORUM, OWNER, forum=True)
        h.store.data['groups'][str(FORUM)]['topics']['77'] = 'Old topic'
        text = await self.refused(h, bad('message thread not found'), topic=77)
        self.assertIn('الموضوع انحذف', text)
        self.assertNotIn('77', h.store.data['groups'][str(FORUM)]['topics'])
        self.assertEqual(h.store.data['drafts'][str(OWNER)]['posts'], {})  # can be sent again elsewhere

    async def test_topic_closed(self):
        h = Harness()
        await h.member(FORUM, OWNER, forum=True)
        h.store.data['groups'][str(FORUM)]['topics']['77'] = 'T'
        self.assertIn('مسكّر', await self.refused(h, bad('TOPIC_CLOSED'), topic=77))

    async def test_bot_kicked(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        text = await self.refused(h, forbidden('bot was kicked from the supergroup chat'))
        self.assertIn('مو بالغروب', text)
        self.assertFalse(h.store.data['groups'][str(GROUP)]['active'])

    async def test_polls_not_allowed(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        self.assertIn('تصويتات', await self.refused(h, bad('not enough rights to send polls to the chat')))

    async def test_code_message_removed_when_poll_is_refused(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        h.session.fail[SendPoll] = [bad('CHAT_SEND_POLLS_FORBIDDEN')]
        await h.press('new')
        await h.text('Output?\nint a = 1;\ncout << a;')
        await h.text('1\n0\nerror')
        await h.press(h.find('correct:')[0])
        await h.press(h.find('skip:')[0])
        await send_now(h)
        deleted = [c for c in h.session.calls if isinstance(c, DeleteMessage)]
        self.assertEqual([(c.chat_id) for c in deleted], [GROUP])  # no lonely code block left in the group
        self.assertTrue(ends_on_menu(h))

    async def test_timeout_is_unconfirmed_and_ends_on_menu(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        h.session.fail[SendPoll] = [lambda m: TelegramNetworkError(method=m, message='timeout')]
        await h.manual_quiz()
        await send_now(h)
        self.assertIn('ما قدرت أتأكد', h.last_text())
        self.assertTrue(ends_on_menu(h))

    async def test_short_flood_wait_is_retried(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        h.session.fail[SendPoll] = [lambda m: TelegramRetryAfter(method=m, message='Too Many Requests', retry_after=0)]
        await h.manual_quiz()
        await send_now(h)
        self.assertEqual(len(h.session.sent(SendPoll)), 2)  # first refused, second posted
        self.assertTrue(h.last_text().startswith('نزل الكويز'))

    async def test_group_upgraded_to_supergroup(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        h.session.fail[SendPoll] = [lambda m: TelegramMigrateToChat(method=m, message='upgraded', migrate_to_chat_id=SUPER)]
        await h.manual_quiz()
        await send_now(h)
        self.assertEqual(h.session.sent(SendPoll)[-1].chat_id, SUPER)
        self.assertIn(str(SUPER), h.store.data['groups'])
        self.assertNotIn(str(GROUP), h.store.data['groups'])
        self.assertTrue(h.last_text().startswith('نزل الكويز'))

    async def test_group_unreachable_before_sending(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        h.session.fail[GetChat] = [forbidden('bot is not a member of the supergroup chat')]
        await h.press(h.find('pub:')[0])
        await h.press(h.find('g:')[0])
        self.assertIn('ما فيني أتأكد من الغروب', h.last_text())
        self.assertTrue(ends_on_menu(h))
        self.assertEqual(h.session.sent(SendPoll), [])

    async def test_bot_left_between_preview_and_confirm(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('pub:')[0])
        await h.press(h.find('g:')[0])
        confirm = h.find('confirm:')[0]
        await h.member(GROUP, STRANGER, joined=False)
        await h.press(confirm)
        self.assertEqual(h.session.sent(SendPoll), [])
        self.assertTrue(ends_on_menu(h))


class ScheduledJobs(unittest.IsolatedAsyncioTestCase):
    def job(self, h, chat=GROUP, **extra):
        d = dict(id='a' * 16, question='q', code='', options=['a', 'b', 'c'], correct=0, explanation='')
        h.store.data['groups'].setdefault(str(GROUP), dict(title='G', active=True, forum=False, topics={}))
        h.store.data['queue']['1'] = dict(owner=OWNER, at=100, when='2030-05-10 08:30', draft=d, chat_id=chat,
                                          thread_id=None, status='queued', anonymous=False, **extra)
        return h.store.data['queue']['1']

    async def run_due(self, h, now=101):
        await S.send_due(h.bot, h.store, asyncio.Lock(), now=now, owners={OWNER},
                         report=lambda item: h.dp['report'](h.bot, item))

    async def test_sent_job_tells_owner_with_menu(self):
        h = Harness()
        self.job(h)
        await self.run_due(h)
        self.assertIn('نزل الكويز المجدول', h.last_text())
        self.assertTrue(ends_on_menu(h))

    async def test_refused_job_explains_why(self):
        h = Harness()
        item = self.job(h)
        h.session.fail[SendPoll] = [bad('not enough rights to send polls to the chat')]
        await self.run_due(h)
        self.assertEqual((item['status'], item['reason']), ('rejected', 'no_polls'))
        self.assertIn('ما نزل', h.last_text())
        self.assertIn('تصويتات', h.last_text())
        await h.press('queue:0')  # the queue view shows the reason too
        self.assertIn('تصويتات', h.last_text())

    async def test_missed_and_blocked_jobs_are_reported(self):
        h = Harness()
        self.job(h)
        await self.run_due(h, now=1000)  # past the grace window
        self.assertIn('فات موعد', h.last_text())
        h = Harness()
        self.job(h, chat=-1009)  # group not in the list
        await self.run_due(h)
        self.assertIn('ما انبعت', h.last_text())

    async def test_one_failure_does_not_stop_the_queue(self):
        h = Harness()
        self.job(h)
        h.store.data['queue']['2'] = dict(h.store.data['queue']['1'], at=101, draft=dict(h.store.data['queue']['1']['draft'], id='b' * 16))
        h.session.fail[SendPoll] = [forbidden('bot was kicked from the supergroup chat')]
        await self.run_due(h, now=102)
        statuses = [h.store.data['queue'][k]['status'] for k in ('1', '2')]
        self.assertEqual(statuses, ['rejected', 'blocked'])  # after the kick, no second attempt in that group

    async def test_restart_summary(self):
        h = Harness()
        self.job(h)
        h.store.data['queue']['2'] = dict(h.store.data['queue']['1'], status='sending')
        changed = S.restore(h.store, 500)
        await h.dp['startup_report'](h.bot, changed)
        self.assertIn('1 كويزات', h.last_text())
        self.assertIn('فات موعد 1', h.last_text())
        self.assertTrue(ends_on_menu(h))

    async def test_settle_ends_on_menu(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('add:')[0])
        await h.press('plan')
        await h.press(h.find('g:')[0])
        await h.press(h.find('d:')[1])
        flow = h.find('h:')[0].split(':')[1]
        await h.press(f'h:{flow}:0830')
        await h.press(f'hd:{flow}')
        await h.press(h.find('settle:')[0])
        self.assertIn('تثبّتت 1', h.last_text())
        self.assertTrue(ends_on_menu(h))

    async def test_ten_code_quizzes_plan_fits_telegram_limit(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        code = '\n'.join(f'int v{i} = {i}; // ' + 'x' * 60 for i in range(18))
        basket = h.store.data['batch'].setdefault(str(OWNER), {})
        for i in range(10):
            basket[f'{i:016x}'] = dict(id=f'{i:016x}', question='q' * 290, code=code, options=['a' * 90, 'b' * 90, 'c' * 90],
                                       correct=0, explanation='e' * 190)
        await h.press('plan')
        await h.press(h.find('g:')[0])
        await h.press(h.find('d:')[1])
        flow = h.find('h:')[0].split(':')[1]
        await h.press(f'h:{flow}:0830')
        await h.press(f'hd:{flow}')
        self.assertTrue(h.find('settle:'))
        self.assertTrue(all(Q.text_units(m.text) <= 4096 for m in h.session.sent()))


class GroupCommands(unittest.IsolatedAsyncioTestCase):
    def group_msg(self, h, text, uid=OWNER, thread=None):
        cmd = text.split()[0]
        return Message(message_id=h.nid(), date=now_utc(), chat=Chat(id=FORUM, type='supergroup', title='F', is_forum=True),
                       from_user=user(uid), text=text, message_thread_id=thread, is_topic_message=bool(thread),
                       entities=[MessageEntity(type='bot_command', offset=0, length=len(cmd))])

    async def test_start_in_group_opens_menu_in_private(self):
        h = Harness()
        await h.feed(message=self.group_msg(h, '/start@quiz_bot'))
        self.assertEqual(h.session.sent()[-1].chat_id, OWNER)
        self.assertTrue(ends_on_menu(h))
        before = len(h.session.sent())
        await h.feed(message=self.group_msg(h, '/menu@quiz_bot', uid=STRANGER))
        self.assertEqual(len(h.session.sent()), before)  # strangers get nothing

    async def test_here_and_register_reply_with_menu(self):
        h = Harness()
        await h.feed(message=self.group_msg(h, '/here@quiz_bot واجبات', thread=88))
        self.assertIn('واجبات', h.last_text())
        self.assertTrue(ends_on_menu(h))
        await h.feed(message=self.group_msg(h, '/register@quiz_bot'))
        self.assertIn('صار بقائمة', h.last_text())
        self.assertTrue(ends_on_menu(h))

    async def test_bot_added_to_group_notifies_with_menu(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        self.assertIn('انضفت', h.last_text())
        self.assertTrue(ends_on_menu(h))


class PrivateChatNeverSilent(unittest.IsolatedAsyncioTestCase):
    async def test_free_text_and_unknown_command_show_menu(self):
        h = Harness()
        await h.text('مرحبا')
        self.assertIn('اختار من القائمة', h.last_text())
        await h.text('/foo')
        self.assertTrue(ends_on_menu(h))
        await h.text('/menu')
        self.assertIn('شو بتعمل الأزرار', h.last_text())

    async def test_student_gets_student_menu(self):
        h = Harness()
        await h.text('hi', uid=STRANGER)
        self.assertEqual(h.buttons(), ['bank', 'language', 'developer'])  # the quiz bank is open to everyone

    async def test_developer_card_has_html_and_links(self):
        h = Harness()
        await h.press('developer', uid=STRANGER)
        call = h.session.sent()[-1]
        self.assertEqual(call.parse_mode, 'HTML')
        self.assertIn('<b>👨‍💻 أحمد الحريري</b>', call.text)
        urls = [b.url for row in call.reply_markup.inline_keyboard for b in row if b.url]
        self.assertEqual(urls, [B.SITE, *B.DEV_LINKS.values()])
        self.assertEqual(h.buttons()[-1], 'menu')

    async def test_photo_during_question_asks_for_text(self):
        h = Harness()
        await h.press('new')
        photo = Message(message_id=h.nid(), date=now_utc(), chat=Chat(id=OWNER, type='private'), from_user=user(OWNER),
                        photo=[PhotoSize(file_id='f', file_unique_id='u', width=1, height=1)])
        await h.feed(message=photo)
        self.assertIn('بدها رسالة نصية', h.last_text())
        self.assertEqual(h.buttons(), ['stop'])

    async def test_text_while_choosing_group_points_to_buttons(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('pub:')[0])
        await h.text('ابعته')
        self.assertIn('كمّل بالأزرار', h.last_text())

    async def test_text_while_ai_works_says_still_working(self):
        release = asyncio.Event()
        ai = FakeAI(release=release)
        h = Harness(ai=Q.AISetup(ai, 'gemini', ai))
        await h.press('idea')
        await h.text('فكرة')
        await h.text('وينك؟')
        self.assertIn('لسا عم جهّز', h.last_text())
        release.set()
        await asyncio.gather(*h.dp['background'])

    async def test_stop_at_every_step_returns_to_menu(self):
        h = Harness()
        for steps in ([], ['Q?'], ['Q?', 'a\nb\nc']):
            await h.press('new')
            for step in steps:
                await h.text(step)
            await h.press('stop')
            self.assertIn('وقّفت التحرير', h.last_text())
            self.assertTrue(ends_on_menu(h))
            await h.text('stray text')  # nothing left waiting
            self.assertIn('اختار من القائمة', h.last_text())

    async def test_cancel_command(self):
        h = Harness()
        await h.press('new')
        await h.text('/cancel')
        self.assertIn('وقّفت التحرير', h.last_text())
        self.assertTrue(ends_on_menu(h))

    async def test_unexpected_error_ends_on_menu(self):
        h = Harness()
        h.session.fail[SendMessage] = [lambda m: ValueError('boom')]
        await h.text('/start')
        self.assertIn('خطأ غير متوقع', h.last_text())
        self.assertTrue(ends_on_menu(h))


class TypedQuizMistakes(unittest.IsolatedAsyncioTestCase):
    async def test_long_question_is_explained(self):
        h = Harness()
        await h.press('new')
        await h.text('س' * 320)
        texts = private_texts(h)
        self.assertIn('320', texts[-2])
        self.assertIn('ابعت نص السؤال', texts[-1])

    async def test_options_with_blank_lines_and_labels(self):
        h = Harness()
        await h.press('new')
        await h.text('Q?')
        await h.text('A) one\n\nB) two\n\nC) three')
        self.assertEqual(h.find('correct:')[0].split(':')[0], 'correct')
        await h.text('b')  # typing the letter works like the button
        await h.press(h.find('skip:')[0])
        self.assertEqual(h.store.data['drafts'][str(OWNER)]['options'], ['one', 'two', 'three'])
        self.assertEqual(h.store.data['drafts'][str(OWNER)]['correct'], 1)
        self.assertNotIn('A) A)', h.last_text())

    async def test_wrong_option_count_and_duplicates(self):
        h = Harness()
        await h.press('new')
        await h.text('Q?')
        await h.text('one\ntwo')
        self.assertIn('وصلني 2', private_texts(h)[-2])
        await h.text('one\nOne\ntwo')
        self.assertIn('متطابقين', private_texts(h)[-2])
        await h.text('one\n' + 'x' * 120 + '\ntwo')
        self.assertIn('الخيار 2', private_texts(h)[-2])

    async def test_long_explanation_is_explained(self):
        h = Harness()
        await h.press('new')
        await h.text('Q?')
        await h.text('a\nb\nc')
        await h.press(h.find('correct:')[0])
        await h.text('a\nb\nc\nd')
        self.assertIn('3 نزلات', private_texts(h)[-2])
        self.assertTrue(h.find('skip:'))

    async def test_python_code_goes_in_its_own_message(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.press('new')
        await h.text('ما ناتج الكود؟\ndef f(x):\n    return x * 2\nprint(f(3))')
        await h.text('6\n3\nخطأ')
        await h.press(h.find('correct:')[0])
        await h.press(h.find('skip:')[0])
        d = h.store.data['drafts'][str(OWNER)]
        self.assertEqual(d['question'], 'ما ناتج الكود؟')
        self.assertIn('\n    return x * 2\n', d['code'])
        await send_now(h)
        group = [m for m in h.session.sent() if m.chat_id == GROUP]
        self.assertEqual(group[0].text, '<pre>def f(x):\n    return x * 2\nprint(f(3))</pre>')

    async def test_code_marked_as_pre_in_telegram(self):
        h = Harness()
        await h.press('new')
        raw = 'شو بيطبع؟\nx = [1, 2]\nprint(len(x))'
        start = len('شو بيطبع؟\n')
        msg = Message(message_id=h.nid(), date=now_utc(), chat=Chat(id=OWNER, type='private'), from_user=user(OWNER),
                      text=raw, entities=[MessageEntity(type='pre', offset=start, length=len(raw) - start)])
        await h.feed(message=msg)
        await h.text('a\nb\nc')
        await h.press(h.find('correct:')[0])
        await h.press(h.find('skip:')[0])
        d = h.store.data['drafts'][str(OWNER)]
        self.assertEqual((d['question'], d['code']), ('شو بيطبع؟', 'x = [1, 2]\nprint(len(x))'))

    async def test_math_lines_stay_in_the_question(self):
        self.assertEqual(Q.split_code('إذا كان س = 5\nكم س+1؟')[1], '')
        self.assertEqual(Q.split_code('اختر الجواب الصحيح:\nما عاصمة سوريا؟')[1], '')


class ModelOutputCleanup(unittest.TestCase):
    def test_markdown_and_mangled_code(self):
        d = Q.validate(dict(question='What does `int x` **store**?', code='```cpp\nint a;\\nint b; // &lt;x&gt;\n```',
                            options=['`1`', '2', '3'], correct=0, explanation='**bold** reason'))
        self.assertEqual(d['question'], 'What does "int x" store?')
        self.assertEqual(d['code'], 'int a;\nint b; // <x>')
        self.assertEqual(d['options'][0], '"1"')
        self.assertEqual(d['explanation'], 'bold reason')

    def test_json_in_fences_or_with_words(self):
        self.assertEqual(Q.load_json('```json\n{"a": 1}\n```'), {'a': 1})
        self.assertEqual(Q.load_json('Here it is: {"a": 1} done'), {'a': 1})
        with self.assertRaises(ValueError):
            Q.load_json('no json here')

    def test_code_message_escapes_html(self):
        self.assertEqual(S.code_html('if (a < b && c > d) {}'), '<pre>if (a &lt; b &amp;&amp; c &gt; d) {}</pre>')


class Helpers(unittest.TestCase):
    def test_chunks_keep_every_character_and_the_limit(self):
        text = '\n\n'.join(['ص' * 1500, 'x' * 5000, 'y\n' * 3000])
        parts = B.chunks(text)
        self.assertTrue(all(Q.text_units(p) <= B.TG_LIMIT for p in parts))
        self.assertEqual(''.join(parts).replace('\n', ''), text.replace('\n', ''))
        self.assertEqual(B.chunks('short'), ['short'])

    def test_send_error_reasons(self):
        cases = {'message thread not found': 'topic_gone', 'TOPIC_CLOSED': 'topic_closed',
                 'bot was kicked from the group chat': 'kicked', 'chat not found': 'kicked',
                 'not enough rights to send polls to the chat': 'no_polls',
                 'CHAT_WRITE_FORBIDDEN': 'no_rights', 'message is too long': 'too_long', 'something new': 'other'}
        for text, reason in cases.items():
            self.assertEqual(S.send_error(TelegramBadRequest(method=None, message=text)), reason, text)

    def test_post_link(self):
        self.assertEqual(S.post_link(-1001234, 5), 'https://t.me/c/1234/5')
        self.assertEqual(S.post_link(-1001234, 5, 9), 'https://t.me/c/1234/9/5')
        self.assertIsNone(S.post_link(-1234, 5))  # basic groups have no message links

    def test_split_options(self):
        self.assertEqual(Q.split_options('1. a\n2. b\n3. c'), ['a', 'b', 'c'])
        self.assertEqual(Q.split_options('أ) نعم\nب) لا\nج) ربما'), ['نعم', 'لا', 'ربما'])
        self.assertEqual(Q.split_options('A) x\nfoo\nC) z'), ['A) x', 'foo', 'C) z'])  # only full label sets


if __name__ == '__main__':
    unittest.main()
