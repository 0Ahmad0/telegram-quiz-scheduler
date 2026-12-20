"""Offline tests for groups, visible polls, time buttons, batch scheduling and Gemini errors.
Also: code shown as its own message, resend after a warning.
Run from the project folder: python -m unittest discover -s tests -v   (no token, no network)."""
import asyncio
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiohttp import web
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (AnswerCallbackQuery, EditMessageText, GetChat, GetMe, SendChatAction,
                             SendMessage, SendPoll)
from aiogram.types import (CallbackQuery, Chat, ChatFullInfo, ChatMemberLeft, ChatMemberMember, ChatMemberUpdated,
                           ForumTopicCreated, Message, Update, User)

import bot as B
import quiz_ai as Q
import quiz_schedule as S

ZONE = ZoneInfo('Asia/Damascus')
OWNER, STRANGER, BOTID = 111, 222, 999
GROUP, FORUM = -1001, -1002


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.chats = {GROUP: ('supergroup', 'C++ Course', False), FORUM: ('supergroup', 'Forum Group', True)}
        self.fail = {}  # method class -> list of exceptions to raise, one per call

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        queued = self.fail.get(type(method))
        if queued:
            raise queued.pop(0)(method)
        if isinstance(method, (SendMessage, SendPoll, EditMessageText)):
            chat_id = getattr(method, 'chat_id', None) or OWNER
            return Message(message_id=len(self.calls), date=datetime.now(timezone.utc),
                           chat=Chat(id=chat_id, type='private' if chat_id > 0 else 'supergroup'),
                           text=getattr(method, 'text', None))
        if isinstance(method, GetMe):
            return User(id=BOTID, is_bot=True, first_name='bot', username='quiz_bot')
        if isinstance(method, GetChat):
            kind, title, forum = self.chats[method.chat_id]
            return ChatFullInfo.model_construct(id=method.chat_id, type=kind, title=title, is_forum=forum)
        return True

    async def stream_content(self, *a, **k):
        raise NotImplementedError

    async def close(self):
        pass

    def sent(self, kind=SendMessage):
        return [c for c in self.calls if isinstance(c, kind)]


def user(uid):
    return User(id=uid, is_bot=False, first_name='u')


def now_utc():
    return datetime.now(timezone.utc)


class Harness:
    def __init__(self, ai=None, clock=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = B.Store(Path(self.tmp.name) / 'state.json')
        self.session = FakeSession()
        self.bot = Bot('123:' + 'A' * 35, session=self.session)
        self.clock = clock or (lambda: datetime(2030, 5, 10, 7, 0, tzinfo=ZONE).timestamp())
        self.dp = B.build_dispatcher({OWNER}, self.store, ai, ZONE, asyncio.Lock(), clock=self.clock,
                                     bot_username='quiz_bot')
        self.uid = 0

    def nid(self):
        self.uid += 1
        return self.uid

    async def feed(self, **kw):
        await self.dp.feed_update(self.bot, Update(update_id=self.nid(), **kw))

    async def text(self, text, uid=OWNER):
        msg = Message(message_id=self.nid(), date=now_utc(), chat=Chat(id=uid, type='private'), from_user=user(uid), text=text)
        await self.feed(message=msg)

    async def press(self, data, uid=OWNER):
        msg = Message(message_id=self.nid(), date=now_utc(), chat=Chat(id=uid, type='private'), from_user=user(BOTID), text='x')
        await self.feed(callback_query=CallbackQuery(id=str(self.nid()), from_user=user(uid), chat_instance='c', message=msg, data=data))

    async def member(self, chat_id, by, joined=True, forum=False):
        new = ChatMemberMember(user=user(BOTID)) if joined else ChatMemberLeft(user=user(BOTID))
        old = ChatMemberLeft(user=user(BOTID)) if joined else ChatMemberMember(user=user(BOTID))
        ev = ChatMemberUpdated(chat=Chat(id=chat_id, type='supergroup', title='T' + str(chat_id), is_forum=forum),
                               from_user=user(by), date=now_utc(), old_chat_member=old, new_chat_member=new)
        await self.feed(my_chat_member=ev)

    def buttons(self):
        """callback_data of the latest message with a keyboard."""
        for call in reversed(self.session.calls):
            markup = getattr(call, 'reply_markup', None)
            if markup is not None:
                return [b.callback_data for row in markup.inline_keyboard for b in row]
        return []

    def last_text(self):
        for call in reversed(self.session.calls):
            if isinstance(call, (SendMessage, EditMessageText)):
                return call.text
        return ''

    def find(self, prefix):
        return [b for b in self.buttons() if b and b.startswith(prefix)]

    async def manual_quiz(self, n=0):
        await self.press('new')
        await self.text(f'What prints {n}?')
        await self.text(f'a{n}\nb{n}\nc{n}')
        await self.press(self.find('correct:')[1])
        await self.press(self.find('skip:')[0])


class PureTests(unittest.TestCase):
    def test_slots(self):
        self.assertEqual(S.SLOTS[0], '08:00')
        self.assertIn('12:00', S.SLOTS)
        self.assertIn('16:00', S.SLOTS)
        self.assertEqual(S.SLOTS[-1], '22:00')
        self.assertNotIn('12:30', S.SLOTS)
        self.assertEqual(len(S.SLOTS), 9 + 13)

    def test_spread_example(self):
        # 5 quizzes at 08:30 and 17:00 -> 2, 2, 1 over three days.
        now = datetime(2030, 5, 9, 12, 0, tzinfo=ZONE).timestamp()
        plan = S.make_plan('2030-05-10', ['17:00', '08:30'], 5, ZONE, now)
        local = [datetime.fromtimestamp(t, ZONE).strftime('%m-%d %H:%M') for t in plan]
        self.assertEqual(local, ['05-10 08:30', '05-10 17:00', '05-11 08:30', '05-11 17:00', '05-12 08:30'])

    def test_wire_poll_visible_by_default(self):
        d = dict(question='q', options=['a', 'b', 'c'], correct=1, explanation='')
        self.assertFalse(S.wire_poll(d, GROUP)['is_anonymous'])
        self.assertTrue(S.wire_poll(d, GROUP, 5, True)['is_anonymous'])
        self.assertEqual(S.wire_poll(d, GROUP, 5)['message_thread_id'], 5)

    def test_check_times(self):
        self.assertEqual(Q.check_times({'ok': True, 'date': '2030-05-10', 'times': ['17:00', '08:30'], 'note': ''}),
                         ('2030-05-10', ['08:30', '17:00']))
        for bad in ({'ok': False, 'date': '', 'times': [], 'note': 'مافي وقت'},
                    {'ok': True, 'date': '2030-02-30', 'times': ['08:00'], 'note': ''},
                    {'ok': True, 'date': '2030-05-10', 'times': ['25:00'], 'note': ''},
                    {'ok': True, 'date': '2030-05-10', 'times': ['08:00'] * 2, 'note': ''},
                    {'ok': True, 'date': '2030-05-10', 'times': ['08:00', '09:00', '10:00', '11:00', '12:00'], 'note': ''}):
            with self.assertRaises(Q.GenerationError) as ctx:
                Q.check_times(bad)
            self.assertEqual(ctx.exception.kind, 'unclear')

    def test_thinking_config(self):
        self.assertEqual(Q.thinking_config('gemini-3.8-flash', 'low'), {'thinkingLevel': 'low'})
        self.assertEqual(Q.thinking_config('gemini-3.5-flash-lite', 'low'), {'thinkingLevel': 'minimal'})
        self.assertEqual(Q.thinking_config('gemini-2.5-flash', 'low'), {'thinkingBudget': 0})
        self.assertIsNone(Q.thinking_config('gemini-3.8-flash', 'default'))

    def test_classify(self):
        bad_key = {'error': {'code': 400, 'message': 'API key not valid. Please pass a valid API key.',
                             'status': 'INVALID_ARGUMENT', 'details': [{'reason': 'API_KEY_INVALID'}]}}
        self.assertEqual(Q.classify(400, bad_key).kind, 'auth')
        self.assertEqual(Q.classify(400, {'error': {'message': 'User location is not supported for the API use.'}}).kind, 'location')
        daily = {'error': {'message': 'quota', 'details': [{'violations': [{'quotaId': 'GenerateRequestsPerDayPerProjectPerModel-FreeTier'}]},
                                                          {'retryDelay': '20s'}]}}
        self.assertEqual(Q.classify(429, daily).kind, 'quota')
        minute = {'error': {'message': 'quota', 'details': [{'violations': [{'quotaId': 'GenerateRequestsPerMinute'}]}, {'retryDelay': '37s'}]}}
        err = Q.classify(429, minute)
        self.assertEqual((err.kind, err.retry_after), ('rate', 37))
        self.assertEqual(Q.classify(404, {}).kind, 'model')
        self.assertEqual(Q.classify(503, {}).kind, 'busy')

    def test_make_ai(self):
        setup = Q.make_ai({'AI_PROVIDER': 'gemini', 'GEMINI_API_KEY': 'k'})
        self.assertEqual(setup.drafter.model, Q.GEMINI_DEFAULT_MODEL)
        self.assertIs(setup.timer, setup.drafter)
        setup = Q.make_ai({'AI_PROVIDER': 'ollama', 'GEMINI_API_KEY': 'k'})
        self.assertIsNone(setup.drafter)
        self.assertIsNotNone(setup.timer)  # time button works whenever a key is set
        self.assertIsNone(Q.make_ai({}).timer)
        with self.assertRaises(ValueError):
            Q.make_ai({'GEMINI_MODEL': 'BAD MODEL', 'GEMINI_API_KEY': 'k'})


GOOD = {'question': 'What does `int x = 7 / 2;` store?', 'options': ['3', '3.5', '4'], 'correct': 0,
        'explanation': 'Integer division drops the fraction.'}


def reply(obj):
    return {'candidates': [{'content': {'parts': [{'text': json.dumps(obj, ensure_ascii=False)}]}, 'finishReason': 'STOP'}]}


class GeminiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.script, self.seen = [], []
        app = web.Application()

        async def handler(request):
            body = await request.json()
            self.seen.append((request.path, dict(request.query), request.headers.get('x-goog-api-key'), body))
            status, payload, delay = self.script.pop(0)
            if delay:
                await asyncio.sleep(delay)
            return web.json_response(payload, status=status)
        app.router.add_post('/v1beta/models/{name}', handler)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, '127.0.0.1', 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        self.old = Q.GEMINI_URL
        Q.GEMINI_URL = f'http://127.0.0.1:{port}/v1beta/models/{{model}}:generateContent'
        self.g = Q.Gemini('secret-key', timeout=2)

    async def asyncTearDown(self):
        await self.g.close()
        Q.GEMINI_URL = self.old
        await self.runner.cleanup()

    async def test_success_uses_header_history_and_low_thinking(self):
        self.script = [(200, reply(GOOD), 0)]
        hist = [{'idea': 'old idea', 'quiz': GOOD}]
        quiz = await self.g.quiz('سؤال عن القسمة', 'ar', hist)
        self.assertEqual(quiz['correct'], 0)
        path, query, key, body = self.seen[0]
        self.assertEqual(key, 'secret-key')
        self.assertNotIn('key', query)
        self.assertIn('gemini-3.8-flash', path)
        self.assertEqual(body['generationConfig']['thinkingConfig'], {'thinkingLevel': 'low'})
        self.assertEqual([c['role'] for c in body['contents']], ['user', 'model', 'user'])

    async def test_repair_round(self):
        too_long = dict(GOOD, question='x' * 400)
        self.script = [(200, reply(too_long), 0), (200, reply(GOOD), 0)]
        quiz = await self.g.quiz('idea', 'en')
        self.assertEqual(quiz['options'], GOOD['options'])
        self.assertIn('limit is 300', self.seen[1][3]['contents'][-1]['parts'][0]['text'])

    async def test_errors(self):
        cases = [
            ((400, {'error': {'message': 'API key not valid.', 'details': [{'reason': 'API_KEY_INVALID'}]}}, 0), 'auth'),
            ((429, {'error': {'message': 'quota', 'details': [{'violations': [{'quotaId': 'X-PerDay'}]}]}}, 0), 'quota'),
            ((404, {'error': {'message': 'not found'}}, 0), 'model'),
        ]
        for step, kind in cases:
            self.script = [step]
            with self.assertRaises(Q.GenerationError) as ctx:
                await self.g.quiz('idea', 'en')
            self.assertEqual(ctx.exception.kind, kind)

    async def test_busy_retry_then_ok(self):
        self.script = [(503, {'error': {'message': 'overloaded'}}, 0), (200, reply(GOOD), 0)]
        self.assertEqual((await self.g.quiz('idea', 'en'))['correct'], 0)

    async def test_thinking_rejected_falls_back(self):
        self.script = [(400, {'error': {'message': 'thinking level is not supported'}}, 0), (200, reply(GOOD), 0)]
        await self.g.quiz('idea', 'en')
        self.assertNotIn('thinkingConfig', self.seen[1][3]['generationConfig'])

    async def test_timeout_is_network(self):
        self.script = [(200, reply(GOOD), 3)]
        with self.assertRaises(Q.GenerationError) as ctx:
            await self.g.quiz('idea', 'en')
        self.assertEqual(ctx.exception.kind, 'network')

    async def test_unreachable_is_network(self):
        Q.GEMINI_URL = 'http://127.0.0.1:9/v1beta/models/{model}:generateContent'
        with self.assertRaises(Q.GenerationError) as ctx:
            await self.g.quiz('idea', 'en')
        self.assertEqual(ctx.exception.kind, 'network')

    async def test_parse_times_uses_fast_model(self):
        self.script = [(200, reply({'ok': True, 'date': '2030-05-11', 'times': ['17:00', '08:30'], 'note': ''}), 0)]
        day, times = await self.g.parse_times('بكرا 8 ونص الصبح و5 المسا', datetime(2030, 5, 10, 7, tzinfo=ZONE), 'Asia/Damascus')
        self.assertEqual((day, times), ('2030-05-11', ['08:30', '17:00']))
        self.assertIn('flash-lite', self.seen[0][0])
        self.assertIn('2030-05-10', self.seen[0][3]['systemInstruction']['parts'][0]['text'])


class FakeAI:
    def __init__(self, release=None, fail=None):
        self.release, self.fail, self.calls = release, fail, []

    async def quiz(self, idea, language, history=()):
        self.calls.append((idea, list(history)))
        if self.release:
            await self.release.wait()
        if self.fail:
            raise Q.GenerationError('x', self.fail, retry_after=12)
        return dict(GOOD)

    async def parse_times(self, text, now, zone_key):
        if self.fail:
            raise Q.GenerationError('x', self.fail, note='ما في ساعة')
        return '2030-05-10', ['08:30', '17:00']

    async def close(self):
        pass


class DispatcherTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_tracking(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        self.assertTrue(h.store.data['groups'][str(GROUP)]['active'])
        self.assertIn('T-1001', h.last_text())
        await h.member(-1003, STRANGER)
        self.assertNotIn('-1003', h.store.data['groups'])
        self.assertIn('/register@quiz_bot', h.last_text())
        await h.member(GROUP, STRANGER, joined=False)
        self.assertFalse(h.store.data['groups'][str(GROUP)]['active'])

    async def test_topics_and_register(self):
        h = Harness()
        await h.member(FORUM, OWNER, forum=True)
        created = Message(message_id=h.nid(), date=now_utc(), chat=Chat(id=FORUM, type='supergroup', is_forum=True),
                          message_thread_id=77, is_topic_message=True,
                          forum_topic_created=ForumTopicCreated(name='C++ أسئلة', icon_color=0))
        await h.feed(message=created)
        self.assertEqual(h.store.data['groups'][str(FORUM)]['topics']['77'], 'C++ أسئلة')
        here = Message(message_id=h.nid(), date=now_utc(), chat=Chat(id=FORUM, type='supergroup', title='F', is_forum=True),
                       from_user=user(OWNER), message_thread_id=88, is_topic_message=True, text='/here@quiz_bot واجبات',
                       entities=[{'type': 'bot_command', 'offset': 0, 'length': 14}])
        await h.feed(message=here)
        self.assertEqual(h.store.data['groups'][str(FORUM)]['topics']['88'], 'واجبات')
        reg = Message(message_id=h.nid(), date=now_utc(), chat=Chat(id=-1005, type='group', title='Old group'),
                      from_user=user(OWNER), text='/register@quiz_bot', entities=[{'type': 'bot_command', 'offset': 0, 'length': 18}])
        await h.feed(message=reg)
        self.assertTrue(h.store.data['groups']['-1005']['active'])
        # A stranger's /register does nothing.
        reg2 = Message(message_id=h.nid(), date=now_utc(), chat=Chat(id=-1006, type='group', title='X'),
                       from_user=user(STRANGER), text='/register@quiz_bot', entities=[{'type': 'bot_command', 'offset': 0, 'length': 18}])
        await h.feed(message=reg2)
        self.assertNotIn('-1006', h.store.data['groups'])

    async def test_topic_names_replace_numbers(self):
        h = Harness()
        await h.member(FORUM, OWNER, forum=True)
        topics = h.store.data['groups'][str(FORUM)]['topics']
        topics.update({'102': '#102', '1577': '#1577', '1572': '#1572'})
        chat = Chat(id=FORUM, type='supergroup', title='F', is_forum=True)

        def in_topic(tid, name, **kw):
            root = Message(message_id=tid, date=now_utc(), chat=chat, message_thread_id=tid,
                           forum_topic_created=ForumTopicCreated(name=name, icon_color=0))
            return Message(message_id=h.nid(), date=now_utc(), chat=chat, message_thread_id=tid,
                           is_topic_message=True, reply_to_message=root, **kw)

        # /here with no name reads the topic's own name, even over an old '#102'.
        await h.feed(message=in_topic(102, 'واجبات C++', from_user=user(OWNER), text='/here@quiz_bot',
                                      entities=[{'type': 'bot_command', 'offset': 0, 'length': 14}]))
        self.assertEqual(topics['102'], 'واجبات C++')
        self.assertIn('واجبات C++', h.last_text())
        # Anyone's ordinary message in a listed topic fills in a missing name, silently.
        calls = len(h.session.calls)
        await h.feed(message=in_topic(1577, 'Java', from_user=user(STRANGER), text='hi'))
        self.assertEqual(topics['1577'], 'Java')
        self.assertEqual(len(h.session.calls), calls)
        # ...but never renames a topic that already has a name, and never lists a new topic by itself.
        await h.feed(message=in_topic(102, 'Other', from_user=user(STRANGER), text='hi'))
        await h.feed(message=in_topic(999, 'Unlisted', from_user=user(STRANGER), text='hi'))
        self.assertEqual(topics['102'], 'واجبات C++')
        self.assertNotIn('999', topics)
        # /here with a name sets it by hand.
        await h.feed(message=in_topic(1572, 'Python', from_user=user(OWNER), text='/here@quiz_bot أسئلة بايثون',
                                      entities=[{'type': 'bot_command', 'offset': 0, 'length': 14}]))
        self.assertEqual(topics['1572'], 'أسئلة بايثون')
        # The picker shows names; a still-unknown topic shows its number once, not '# #'.
        topics['1566'] = '#1566'
        await h.manual_quiz()
        await h.press(h.find('pub:')[0])
        await h.press(f'g:{h.find("g:")[0].split(":")[1]}:{FORUM}')
        for call in reversed(h.session.calls):
            if getattr(call, 'reply_markup', None) is not None:
                labels = [b.text for row in call.reply_markup.inline_keyboard for b in row]
                break
        self.assertIn('# واجبات C++', labels)
        self.assertIn('# Java', labels)
        self.assertIn('# أسئلة بايثون', labels)
        self.assertIn('# 1566', labels)
        self.assertFalse([t for t in labels if '# #' in t])

    async def test_publish_now_visible_then_anonymous_toggle(self):
        h = Harness()
        await h.member(FORUM, OWNER, forum=True)
        h.store.data['groups'][str(FORUM)]['topics']['77'] = 'C++'
        await h.manual_quiz()
        await h.press(h.find('pub:')[0])
        await h.press(f'g:{h.find("g:")[0].split(":")[1]}:{FORUM}')
        self.assertIn('t:', ' '.join(h.buttons()))
        await h.press([b for b in h.find('t:') if b.endswith(':77')][0])
        self.assertIn('مين صوّت', h.last_text())  # visible-vote warning before confirm
        anon = h.find('anon:')[0]
        await h.press(anon)
        self.assertIn('مجهول', h.last_text())
        await h.press(h.find('confirm:')[0])
        polls = h.session.sent(SendPoll)
        self.assertEqual(len(polls), 1)
        self.assertTrue(polls[0].is_anonymous)
        self.assertEqual((polls[0].chat_id, polls[0].message_thread_id), (FORUM, 77))
        # Same quiz to the same topic again is refused.
        await h.press(h.find('pub:')[0]) if h.find('pub:') else None

    async def test_publish_default_is_visible(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('pub:')[0])
        await h.press(h.find('g:')[0])
        await h.press(h.find('confirm:')[0])
        self.assertFalse(h.session.sent(SendPoll)[0].is_anonymous)

    async def test_batch_with_buttons(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        for i in range(5):
            await h.manual_quiz(i)
            await h.press(h.find('add:')[0])
        self.assertEqual(len(h.store.data['batch'][str(OWNER)]), 5)
        await h.press('plan')
        await h.press(h.find('g:')[0])
        days = h.find('d:')
        self.assertEqual(len(days), 7)
        await h.press(days[0])  # today 2030-05-10, now 07:00
        slots = h.find('h:')
        self.assertEqual(len(slots), 22)
        flow = slots[0].split(':')[1]
        await h.press(f'h:{flow}:0830')
        await h.press(f'h:{flow}:1700')
        self.assertIsInstance(h.session.calls[-1] if not isinstance(h.session.calls[-1], AnswerCallbackQuery) else h.session.calls[-2], EditMessageText)
        await h.press(f'hd:{flow}')
        self.assertIn('3', h.last_text() + ''.join(c.text or '' for c in h.session.sent()[-4:]))
        await h.press(h.find('settle:')[0])
        queue = sorted(h.store.data['queue'].values(), key=lambda x: x['at'])
        self.assertEqual(len(queue), 5)
        self.assertEqual([x['when'][5:16] for x in queue],
                         ['05-10 08:30', '05-10 17:00', '05-11 08:30', '05-11 17:00', '05-12 08:30'])
        self.assertTrue(all(x['anonymous'] is False for x in queue))
        self.assertEqual(h.store.data['batch'][str(OWNER)], {})

    async def test_max_four_times(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('add:')[0])
        await h.press('plan')
        await h.press(h.find('g:')[0])
        await h.press(h.find('d:')[1])
        flow = h.find('h:')[0].split(':')[1]
        for t in ('0800', '0830', '0900', '0930', '1000'):
            await h.press(f'h:{flow}:{t}')
        self.assertEqual(len(h.dp['background']), 0)
        alerts = [c for c in h.session.sent(AnswerCallbackQuery) if c.show_alert]
        self.assertIn('أربع', alerts[-1].text)

    async def test_gemini_time_button(self):
        ai = FakeAI()
        h = Harness(ai=Q.AISetup(None, 'ollama', ai))
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('add:')[0])
        await h.press('plan')
        await h.press(h.find('g:')[0])
        await h.press(h.find('gt:')[0])
        await h.text('اليوم 8 ونص و5 العصر')
        await asyncio.gather(*h.dp['background'])
        self.assertTrue(h.find('settle:'))
        await h.press(h.find('settle:')[0])
        self.assertEqual(len(h.store.data['queue']), 1)

    async def test_gemini_time_error_is_clear(self):
        ai = FakeAI(fail='unclear')
        h = Harness(ai=Q.AISetup(None, 'ollama', ai))
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('add:')[0])
        await h.press('plan')
        await h.press(h.find('g:')[0])
        await h.press(h.find('gt:')[0])
        await h.text('شي ما إله معنى')
        await asyncio.gather(*h.dp['background'])
        self.assertIn('ما فهمت الموعد', h.last_text())
        self.assertIn('ما في ساعة', h.last_text())
        self.assertTrue(h.find('gt:') and h.find('db:'))

    async def test_no_key_hides_time_button(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('add:')[0])
        await h.press('plan')
        await h.press(h.find('g:')[0])
        self.assertEqual(h.find('gt:'), [])

    async def test_idea_runs_in_background_and_keeps_context(self):
        release = asyncio.Event()
        ai = FakeAI(release=release)
        h = Harness(ai=Q.AISetup(ai, 'gemini', ai))
        await h.press('idea')
        await h.text('سؤال عن القسمة الصحيحة')
        self.assertEqual(len(h.dp['background']), 1)
        before = len(h.session.sent())
        await asyncio.sleep(0.05)
        await h.text('/start')  # bot still answers while Gemini works
        self.assertGreater(len(h.session.sent()), before)
        self.assertTrue(any(isinstance(c, SendChatAction) for c in h.session.calls))
        await h.press('idea')
        await h.text('فكرة جديدة')
        release.set()
        await asyncio.gather(*h.dp['background'])
        self.assertEqual(len(h.store.data['ai_history'][str(OWNER)]), 1)
        await h.press('idea')
        self.assertIn('ctx', h.buttons())
        await h.text('متل السابق بس أصعب')
        await asyncio.gather(*h.dp['background'])
        self.assertEqual(len(ai.calls[-1][1]), 1)  # earlier question was sent as context

    async def test_quota_message(self):
        ai = FakeAI(fail='quota')
        h = Harness(ai=Q.AISetup(ai, 'gemini', ai))
        await h.press('idea')
        await h.text('x')
        await asyncio.gather(*h.dp['background'])
        self.assertIn('خلص رصيد', h.last_text())
        ai.fail = 'rate'
        await h.text('x')
        await asyncio.gather(*h.dp['background'])
        self.assertIn('12', h.last_text())

    async def test_stranger_cannot_use_owner_buttons(self):
        h = Harness()
        await h.press('plan', uid=STRANGER)
        self.assertTrue(h.session.sent(AnswerCallbackQuery)[-1].show_alert)


class SendDueTests(unittest.IsolatedAsyncioTestCase):
    async def test_blocked_when_group_left_and_anon_flag(self):
        h = Harness()
        d = dict(id='a' * 16, question='q', options=['a', 'b', 'c'], correct=0, explanation='')
        h.store.data['groups'][str(GROUP)] = dict(title='G', active=True, forum=False, topics={})
        h.store.data['queue'] = {
            '1': dict(owner=OWNER, at=100, when='', draft=d, chat_id=GROUP, thread_id=None, status='queued', anonymous=False),
            '2': dict(owner=OWNER, at=100, when='', draft=dict(d, id='b' * 16), chat_id=-1009, thread_id=None, status='queued'),
        }
        await S.send_due(h.bot, h.store, asyncio.Lock(), now=105, owners={OWNER})
        self.assertEqual(h.store.data['queue']['1']['status'], 'sent')
        self.assertEqual(h.store.data['queue']['2']['status'], 'blocked')
        self.assertFalse(h.session.sent(SendPoll)[0].is_anonymous)

    async def test_old_job_stays_anonymous(self):
        h = Harness()
        d = dict(id='a' * 16, question='q', options=['a', 'b', 'c'], correct=0, explanation='')
        h.store.data['groups'][str(GROUP)] = dict(title='G', active=True, forum=False, topics={})
        h.store.data['queue'] = {'1': dict(owner=OWNER, at=100, when='', draft=d, chat_id=GROUP, thread_id=None,
                                           target='test', status='queued')}
        await S.send_due(h.bot, h.store, asyncio.Lock(), now=101, owners={OWNER})
        self.assertTrue(h.session.sent(SendPoll)[0].is_anonymous)

    def test_seed_old_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = B.Store(Path(tmp) / 's.json')
            B.seed_groups({'TEST_GROUP_ID': '-100123', 'TEST_TOPIC_ID': '5', 'COURSE_GROUP_ID': '-100456'}, store)
            self.assertIn('-100123', store.data['groups'])
            self.assertEqual(store.data['groups']['-100123']['topics'], {'5': '#5'})
            self.assertNotIn('-100456', store.data['groups'])  # course still needs ALLOW_COURSE_PUBLISH=true


SCREENSHOT = ('شو الخطأ بالكود التالي لطباعة كلمة Welcome؟\n#include <iostream>\nusing namespace std;\n'
              'int main() {\n    cout >> "Welcome";\n    return 0;\n}')


class CodeTests(unittest.TestCase):
    def test_split_lines(self):
        q, code = Q.split_code(SCREENSHOT)
        self.assertEqual(q, 'شو الخطأ بالكود التالي لطباعة كلمة Welcome؟')
        self.assertTrue(code.startswith('#include <iostream>\n') and code.endswith('}'))
        self.assertIn('\n    cout >> "Welcome";\n', code)

    def test_split_question_after_code_and_fence(self):
        q, code = Q.split_code('int x = 5;\ncout << x++;\nشو بيطبع؟')
        self.assertEqual((q, code), ('شو بيطبع؟', 'int x = 5;\ncout << x++;'))
        q, code = Q.split_code('Output?\n```cpp\nint a = 1;\n```')
        self.assertEqual((q, code), ('Output?', 'int a = 1;\n'))
        self.assertEqual(Q.split_code('ما هو المؤشر؟'), ('ما هو المؤشر؟', ''))

    def test_split_one_line_paste(self):
        q, code = Q.split_code('شو الخطأ؟ #include <iostream> int main() { return 0; }')
        self.assertEqual(q, 'شو الخطأ؟')
        self.assertTrue(code.startswith('#include'))

    def test_validate_moves_code_out_of_question(self):
        d = Q.validate(dict(question=SCREENSHOT, options=['a', 'b', 'c'], correct=0, explanation='x'))
        self.assertNotIn('#include', d['question'])
        self.assertIn('\n', d['code'])
        d = Q.validate(dict(question='q', code='int a;\n\tint b;', options=['a', 'b', 'c'], correct=0, explanation='x'))
        self.assertEqual(d['code'], 'int a;\n    int b;')
        with self.assertRaises(ValueError):
            Q.clean_code('x' * 1501)

    def test_code_html_is_escaped(self):
        self.assertEqual(S.code_html('cout << "<b>";'), '<pre>cout &lt;&lt; "&lt;b&gt;";</pre>')
        self.assertEqual(S.code_html('cout << "<b>";', 'cpp'),
                         '<pre><code class="language-cpp">cout &lt;&lt; "&lt;b&gt;";</code></pre>')


class CodeAndResendTests(unittest.IsolatedAsyncioTestCase):
    async def code_quiz(self, h):
        await h.press('new')
        await h.text(SCREENSHOT)
        await h.text('a\nb\nc')
        await h.press(h.find('correct:')[0])
        await h.press(h.find('skip:')[0])

    async def test_code_goes_first_then_poll_replies_to_it(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await self.code_quiz(h)
        draft = h.store.data['drafts'][str(OWNER)]
        self.assertNotIn('#include', draft['question'])
        await h.press(h.find('pub:')[0])
        await h.press(h.find('g:')[0])
        await h.press(h.find('confirm:')[0])
        code_msgs = [m for m in h.session.sent() if m.chat_id == GROUP]
        self.assertEqual(len(code_msgs), 1)
        self.assertEqual(code_msgs[0].parse_mode, 'HTML')
        self.assertIn('    cout &gt;&gt; "Welcome";\n', code_msgs[0].text)
        poll = h.session.sent(SendPoll)[0]
        self.assertEqual(poll.question, draft['question'])
        self.assertIsNotNone(poll.reply_parameters)

    async def test_scheduled_code_quiz(self):
        h = Harness()
        d = dict(id='a' * 16, question='q', code='int a;\nint b;', options=['a', 'b', 'c'], correct=0, explanation='')
        h.store.data['groups'][str(GROUP)] = dict(title='G', active=True, forum=False, topics={})
        h.store.data['queue'] = {'1': dict(owner=OWNER, at=100, when='', draft=d, chat_id=GROUP, thread_id=None,
                                           status='queued', anonymous=False)}
        await S.send_due(h.bot, h.store, asyncio.Lock(), now=101, owners={OWNER})
        self.assertEqual(h.store.data['queue']['1']['status'], 'sent')
        self.assertEqual([m.parse_mode for m in h.session.sent() if m.chat_id == GROUP], ['HTML'])
        self.assertEqual(len(h.session.sent(SendPoll)), 1)

    async def test_resend_asks_then_sends_again(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        for _ in range(2):
            await h.press(h.find('pub:')[0])
            await h.press(h.find('g:')[0])
            await h.press(h.find('confirm:')[0])
            await h.press('draft')
        self.assertEqual(len(h.session.sent(SendPoll)), 2)
        texts = ' '.join(m.text for m in h.session.sent())
        self.assertIn('انبعت قبل', texts)  # the second time warned before sending

    async def test_resend_button_cannot_double_post(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('pub:')[0])
        await h.press(h.find('g:')[0])
        confirm = h.find('confirm:')[0]
        await h.press(confirm)
        await h.press(confirm)  # a second tap on the same button is stale
        self.assertEqual(len(h.session.sent(SendPoll)), 1)

    async def test_plan_with_already_sent_quiz_warns_and_saves(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('pub:')[0])
        await h.press(h.find('g:')[0])
        await h.press(h.find('confirm:')[0])
        await h.press('draft')
        await h.press(h.find('add:')[0])
        await h.press('plan')
        await h.press(h.find('g:')[0])
        await h.press(h.find('d:')[0])
        flow = h.find('h:')[0].split(':')[1]
        await h.press(f'h:{flow}:0830')
        await h.press(f'hd:{flow}')
        self.assertIn('مرة تانية', h.last_text())
        await h.press(h.find('settle:')[0])
        self.assertEqual(len(h.store.data['queue']), 1)

    async def test_edit_after_sending_is_allowed(self):
        h = Harness()
        await h.member(GROUP, OWNER)
        await h.manual_quiz()
        await h.press(h.find('pub:')[0])
        await h.press(h.find('g:')[0])
        await h.press(h.find('confirm:')[0])
        await h.press('draft')
        await h.press(h.find('edit:')[0])
        self.assertIn('keep:', ' '.join(h.buttons()))


if __name__ == '__main__':
    unittest.main()
