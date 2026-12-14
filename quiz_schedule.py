"""Pure schedule calculations and durable send-state helpers."""
import asyncio
from contextlib import contextmanager, suppress
from datetime import date, datetime, time, timedelta, timezone
import html
import re

from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramMigrateToChat,
                                TelegramNotFound, TelegramRetryAfter)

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
    """Never pick up already-due jobs after a restart, even inside the grace window.
    Returns the jobs whose status changed, so the owners can be told."""
    changed = []
    for item in store.data['queue'].values():
        if item['status'] == 'sending':
            item['status'] = 'uncertain'
            changed.append(item)
        elif item['status'] == 'queued' and item['at'] <= now:
            item['status'] = 'missed'
            changed.append(item)
    if changed:
        store.save()
    return changed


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


# Telegram said no for sure: nothing was posted, so it is safe to explain and offer a retry.
REFUSED = (TelegramBadRequest, TelegramForbiddenError, TelegramNotFound, TelegramRetryAfter)


def send_error(exc):
    """Short reason key for a refused post; the bot turns it into a plain sentence."""
    if isinstance(exc, TelegramRetryAfter):
        return 'flood'
    text = str(getattr(exc, 'message', exc)).lower()
    if 'thread not found' in text or 'topic_deleted' in text or 'topic not found' in text:
        return 'topic_gone'
    if 'topic_closed' in text or 'topic closed' in text:
        return 'topic_closed'
    if 'kicked' in text or 'not a member' in text or 'chat not found' in text or 'deactivated' in text:
        return 'kicked'
    if 'poll' in text and ('forbidden' in text or 'rights' in text or 'not allowed' in text):
        return 'no_polls'
    if 'rights' in text or 'write_forbidden' in text or 'not allowed' in text or 'restricted' in text:
        return 'no_rights'
    if 'too long' in text or 'length' in text or 'invalid' in text:
        return 'too_long'
    return 'other'


def forget_target(store, chat_id, thread_id, reason):
    """Stop offering a destination Telegram says is gone."""
    group = store.data.get('groups', {}).get(str(chat_id))
    if not group:
        return
    if reason == 'kicked':
        group['active'] = False
    elif reason == 'topic_gone' and thread_id is not None:
        group.get('topics', {}).pop(str(thread_id), None)


def migrate(store, old, new):
    """A group upgraded to a supergroup gets a new id: move its entry and its queued jobs."""
    groups = store.data.setdefault('groups', {})
    entry = groups.pop(str(old), None)
    if entry is not None:
        groups[str(new)] = entry
    for item in store.data['queue'].values():
        if item['chat_id'] == old and item['status'] in ('queued', 'sending'):
            item['chat_id'] = new


async def _call(method, *args, **kwargs):
    """One retry when Telegram asks to slow down for a short time."""
    for attempt in range(2):
        try:
            return await method(*args, **kwargs)
        except TelegramRetryAfter as exc:
            if attempt or exc.retry_after > 30:
                raise
            await asyncio.sleep(exc.retry_after)


async def _post(bot, draft, chat_id, thread_id, anonymous, timeout):
    reply_to = code_msg = None
    if draft.get('code'):
        extra = {'message_thread_id': thread_id} if thread_id is not None else {}
        code_msg = await _call(bot.send_message, chat_id, code_html(draft['code']), parse_mode='HTML',
                               request_timeout=timeout, **extra)
        reply_to = code_msg.message_id
    try:
        return await _call(bot.send_poll, **wire_poll(draft, chat_id, thread_id, anonymous, reply_to),
                           request_timeout=timeout)
    except REFUSED:
        # The poll surely failed: do not leave a lonely code block in the group.
        if code_msg is not None:
            with suppress(TelegramAPIError, OSError):
                await bot.delete_message(chat_id, code_msg.message_id)
        raise


async def post_quiz(bot, draft, chat_id, thread_id=None, anonymous=False, timeout=20):
    """Send the code block (if any), then the poll as a reply to it. Returns the poll message.
    If the group became a supergroup, posts to the new id; the caller compares posted.chat.id."""
    try:
        return await _post(bot, draft, chat_id, thread_id, anonymous, timeout)
    except TelegramMigrateToChat as exc:
        return await _post(bot, draft, exc.migrate_to_chat_id, thread_id, anonymous, timeout)


def post_link(chat_id, message_id, thread_id=None):
    """t.me link to a message in a supergroup (members only); None for basic groups."""
    raw = str(chat_id)
    if not raw.startswith('-100') or not message_id:
        return None
    middle = f'{thread_id}/' if thread_id else ''
    return f'https://t.me/c/{raw[4:]}/{middle}{message_id}'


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


async def send_due(bot, store, lock, now=None, owners=None, report=None):
    """Post every job that is due. report(item) is awaited for each finished job, after the lock is free."""
    from time import time as clock
    clock = (lambda: now) if now is not None else clock
    done = []
    async with lock:
        for item in sorted(store.data['queue'].values(), key=lambda x: x['at']):
            if item['status'] != 'queued' or item['at'] > clock():
                continue
            done.append(item)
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
            except REFUSED as exc:
                item['status'], item['reason'] = 'rejected', send_error(exc)
                forget_target(store, chat_id, item.get('thread_id'), item['reason'])
            except (TelegramAPIError, TimeoutError, OSError):
                item['status'] = 'uncertain'
            else:
                item['status'], item['message_id'] = 'sent', posted.message_id
                if posted.chat.id != chat_id:
                    migrate(store, chat_id, posted.chat.id)
                    item['chat_id'] = posted.chat.id
            store.save()
    if report is not None:
        for item in done:
            with suppress(Exception):  # a failed notice never stops the queue
                await report(item)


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
