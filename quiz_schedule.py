"""Pure schedule calculations and durable send-state helpers."""
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
import html
import re

UTC = timezone.utc
MAX_BATCH = 10
GRACE = 30  # seconds, never applied to items already due on startup


def make_plan(day, slots, count, zone, now):
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', day):
        raise ValueError('Use YYYY-MM-DD')
    day = date.fromisoformat(day)
    if not 1 <= len(slots) <= 4 or len(set(slots)) != len(slots):
        raise ValueError('Enter 1-4 distinct times')
    if any(not re.fullmatch(r'[0-9]{2}:[0-9]{2}', x) for x in slots):
        raise ValueError('Use HH:MM')
    times = sorted(time.fromisoformat(x) for x in slots)
    plan = []
    for i in range(count):
        wall = datetime.combine(day + timedelta(days=i // len(times)), times[i % len(times)])
        candidates = set()
        for fold in (0, 1):
            utc = wall.replace(tzinfo=zone, fold=fold).astimezone(UTC)
            if utc.astimezone(zone).replace(tzinfo=None) == wall:
                candidates.add(utc)
        if len(candidates) != 1:
            raise ValueError('Ambiguous or nonexistent local time')
        ts = int(candidates.pop().timestamp())
        if ts <= now:
            raise ValueError('All slots must be in the future')
        plan.append(ts)
    return plan


def display_time(ts, zone):
    return datetime.fromtimestamp(ts, zone).strftime('%Y-%m-%d %H:%M %z') + f' [{zone.key}]'


def snapshot(draft):
    data = {key: draft[key] for key in ('id', 'question', 'options', 'correct', 'explanation')}
    data['code'] = draft.get('code', '')
    return data


def reserved(state, draft_id, chat_id, thread_id=None):
    return any(x['draft']['id'] == draft_id and x['chat_id'] == chat_id
               and x.get('thread_id') == thread_id
               and x['status'] in {'queued', 'sending', 'sent', 'uncertain'}
               for x in state['queue'].values())


def reserved_any(state, draft_id):
    """Active reservation in any topic of any group."""
    return any(x['draft']['id'] == draft_id
               and x['status'] in {'queued', 'sending', 'sent', 'uncertain'}
               for x in state['queue'].values())


def restore(store, now):
    """Never pick up already-due jobs after a restart, even inside the grace window."""
    changed = False
    for item in store.data['queue'].values():
        if item['status'] == 'sending':
            item['status'], changed = 'uncertain', True
        elif item['status'] == 'queued' and item['at'] <= now:
            item['status'], changed = 'missed', True
    if changed:
        store.save()


def wire_poll(draft, chat_id, thread_id=None, anonymous=False, reply_to=None):
    """Native Telegram quiz poll. Non-anonymous by default: members can see who voted for what."""
    poll = dict(chat_id=chat_id, type='quiz', is_anonymous=bool(anonymous),
                question=draft['question'], options=[{'text': x} for x in draft['options']],
                correct_option_ids=[draft['correct']], explanation=draft['explanation'] or None)
    if thread_id is not None:
        poll['message_thread_id'] = thread_id
    if reply_to is not None:
        poll['reply_parameters'] = {'message_id': reply_to, 'allow_sending_without_reply': True}
    return poll


def code_html(code, language=''):
    """A poll question cannot show code formatting, so code goes in its own <pre> message.
    No language by default, since quizzes can be about any programming language."""
    body = html.escape(code, quote=False)
    if language:
        return f'<pre><code class="language-{language}">{body}</code></pre>'
    return f'<pre>{body}</pre>'


async def post_quiz(bot, draft, chat_id, thread_id=None, anonymous=False, timeout=20):
    """Send the code block (if any), then the poll as a reply to it. Returns the poll message."""
    reply_to = None
    if draft.get('code'):
        extra = {'message_thread_id': thread_id} if thread_id is not None else {}
        code_msg = await bot.send_message(chat_id, code_html(draft['code']), parse_mode='HTML',
                                          request_timeout=timeout, **extra)
        reply_to = code_msg.message_id
    return await bot.send_poll(**wire_poll(draft, chat_id, thread_id, anonymous, reply_to), request_timeout=timeout)


def half_hours(start, end):
    """['08:00', '08:30', ..., end] inclusive, every 30 minutes."""
    out, minutes = [], start * 60
    while minutes <= end * 60:
        out.append(f'{minutes // 60:02d}:{minutes % 60:02d}')
        minutes += 30
    return out


SLOTS = half_hours(8, 12) + half_hours(16, 22)  # 08:00-12:00 and 16:00-22:00


def group_ok(store, chat_id):
    group = store.data.get('groups', {}).get(str(chat_id))
    return bool(group and group.get('active'))


async def send_due(bot, store, lock, now=None, owners=None):
    from time import time as clock
    from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
    clock = (lambda: now) if now is not None else clock
    async with lock:
        for item in sorted(store.data['queue'].values(), key=lambda x: x['at']):
            if item['status'] != 'queued' or item['at'] > clock():
                continue
            if clock() > item['at'] + GRACE:
                item['status'] = 'missed'
                store.save()
                continue
            chat_id = item['chat_id']
            # Sent only while the bot is still in that group and the owner is still an owner.
            if not group_ok(store, chat_id) or (owners is not None and item['owner'] not in owners):
                item['status'] = 'blocked'
                store.save()
                continue
            item['status'] = 'sending'
            store.save()
            try:
                # Jobs saved before this version had no 'anonymous' field and were anonymous.
                posted = await post_quiz(bot, item['draft'], chat_id, item.get('thread_id'),
                                         item.get('anonymous', True), timeout=15)
            except (TelegramBadRequest, TelegramForbiddenError):
                item['status'] = 'rejected'
            except (TelegramAPIError, TimeoutError, OSError):
                item['status'] = 'uncertain'
            else:
                item['status'], item['message_id'] = 'sent', posted.message_id
            store.save()


@contextmanager
def only_instance(path):
    """Hold an OS-level lock until exit, including crashes. Do not delete the lock file."""
    import os
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0, 2)
            if handle.tell() == 0:
                handle.write(b'0')
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise SystemExit('Another copy is already using this bot data folder.') from None
        else:
            import fcntl
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise SystemExit('Another copy is already using this bot data folder.') from None
        yield
