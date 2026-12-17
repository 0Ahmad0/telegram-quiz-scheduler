"""Premium (custom) emoji everywhere: every ordinary emoji the bot sends, in message text, buttons, polls and
edits, becomes the premium emoji that the owner chose for it. Telegram allows this when the bot's owner has
Telegram Premium. If Telegram refuses, the same message goes out with ordinary emoji and the reason is logged.

Ids come from two places: EMOJI_<NAME> / EMOJI_MAP settings, and premium emoji the owner sends with /emoji
(saved in data/ so no restart is needed). An emoji with no id stays as it is."""
import logging
import re
from pathlib import Path

from aiogram.client.default import Default
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import EditMessageReplyMarkup, EditMessageText, SendMessage, SendPoll
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, InputPollOption, MessageEntity

VS = '\ufe0f'  # variation selector: '➡️' and '➡' are the same emoji
# Emoji code points (pictographs, symbols, arrows, keycaps' base excluded), joined by ZWJ or modified by skin tones.
_ONE = ('[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2190-\u21FF\u2300-\u23FF\u25A0-\u25FF'
        '\u2934\u2935\u3030\u303D\u3297\u3299\u203C\u2049]\ufe0f?[\U0001F3FB-\U0001F3FF]?')
EMOJI_RE = re.compile(f'{_ONE}(?:\u200d{_ONE})*')
SKIP_HTML = re.compile(r'(<pre\b.*?</pre>|<code\b.*?</code>|<tg-emoji\b.*?</tg-emoji>|<[^>]*>)', re.S | re.I)
SOURCES = ('bot.py', 'quiz_bank.py', 'quiz_schedule.py')


def norm(emoji):
    return emoji.replace(VS, '')


def units(text):
    """Length in UTF-16 code units, the way Telegram counts entity offsets."""
    return len(text.encode('utf-16-le')) // 2


def used_emoji(folder=None):
    """Every distinct emoji written in the bot's own code and texts, in order of first use."""
    folder = Path(folder or Path(__file__).resolve().parent)
    seen = {}
    for name in SOURCES:
        path = folder / name
        if path.exists():
            for m in EMOJI_RE.finditer(path.read_text(encoding='utf-8')):
                seen.setdefault(norm(m.group()), m.group())
    return list(seen.values())


def parse_map(raw):
    """EMOJI_MAP setting: '⭐:5368324170671202286,🧠:5368…' (spaces allowed). Raises ValueError if malformed."""
    table = {}
    for part in (raw or '').split(','):
        part = part.strip()
        if not part:
            continue
        emoji, _, cid = part.rpartition(':')
        emoji, cid = emoji.strip(), cid.strip()
        if not emoji or not re.fullmatch(r'[0-9]{5,25}', cid):
            raise ValueError('EMOJI_MAP must look like ⭐:5368324170671202286,🧠:5368324170671202287')
        table[norm(emoji)] = cid
    return table


class EmojiMap:
    """Ordinary emoji -> premium emoji id. Settings first; ids the owner sends with /emoji override them."""

    def __init__(self, base=None, store=None):
        self.base = {norm(k): v for k, v in (base or {}).items()}
        self.store = store
        self._cache = (None, None)

    @property
    def saved(self):
        if self.store is None:
            return {}
        return self.store.data.setdefault('emoji_map', {})

    def table(self):
        return {**self.base, **self.saved}

    def __bool__(self):
        return bool(self.base or self.saved)

    def remember(self, pairs):
        for emoji, cid in pairs:
            self.saved[norm(emoji)] = cid
        if self.store is not None:
            self.store.save()

    def forget(self):
        self.saved.clear()
        if self.store is not None:
            self.store.save()

    def pattern(self):
        table = self.table()
        key = tuple(sorted(table.items()))
        if self._cache[0] != key:
            alts = sorted(table, key=len, reverse=True)
            body = '|'.join(''.join(re.escape(ch) + (VS + '?' if ch != VS else '') for ch in e) for e in alts)
            self._cache = (key, re.compile(body) if body else None)
        return self._cache[1], table

    # ----- conversions -----

    def html(self, text):
        """HTML text with each known emoji wrapped in <tg-emoji>, leaving tags, code blocks and existing ones."""
        rx, table = self.pattern()
        if rx is None or not text:
            return text
        out = []
        for i, part in enumerate(SKIP_HTML.split(text)):
            if i % 2:
                out.append(part)
            else:
                out.append(rx.sub(lambda m: f'<tg-emoji emoji-id="{table[norm(m.group())]}">{m.group()}</tg-emoji>', part))
        return ''.join(out)

    def entities(self, text, entities=None):
        """custom_emoji entities for plain text, added to the ones it has (none inside code)."""
        rx, table = self.pattern()
        if rx is None or not text:
            return None
        entities = list(entities or ())
        code = [(e.offset, e.offset + e.length) for e in entities if e.type in ('pre', 'code', 'custom_emoji')]
        added = []
        for m in rx.finditer(text):
            start = units(text[:m.start()])
            length = units(m.group())
            if any(a < start + length and start < b for a, b in code):
                continue
            added.append(MessageEntity(type='custom_emoji', offset=start, length=length,
                                       custom_emoji_id=table[norm(m.group())]))
        if not added:
            return None
        return sorted(entities + added, key=lambda e: (e.offset, -e.length))

    def button(self, b):
        """A button whose text starts with a known emoji gets it as its premium icon instead."""
        if not isinstance(b, InlineKeyboardButton) or b.icon_custom_emoji_id:
            return b
        rx, table = self.pattern()
        m = rx.match(b.text) if rx else None
        if m is None or not b.text[m.end():].strip():
            return b
        return b.model_copy(update=dict(icon_custom_emoji_id=table[norm(m.group())], text=b.text[m.end():].strip()))

    def markup(self, markup):
        if not isinstance(markup, InlineKeyboardMarkup):
            return markup
        rows = [[self.button(b) for b in row] for row in markup.inline_keyboard]
        return markup if rows == markup.inline_keyboard else InlineKeyboardMarkup(inline_keyboard=rows)


class PremiumEmoji(BaseRequestMiddleware):
    """Bot session middleware: rewrites outgoing messages, edits, polls and keyboards with premium emoji."""

    def __init__(self, emoji_map):
        self.map = emoji_map

    @staticmethod
    def _mode(bot, value):
        if isinstance(value, Default):
            return getattr(bot.default, value.name, None) if bot.default else None
        return value

    def _text(self, bot, text, mode, entities):
        """(text, mode, entities) with premium emoji, or None when nothing changes."""
        mode = self._mode(bot, mode)
        if not text:
            return None
        if mode and str(mode).upper() == 'HTML':
            new = self.map.html(text)
            return None if new == text else (new, mode, entities)
        if mode:
            return None  # Markdown is left as it is
        new = self.map.entities(text, entities)
        return None if new is None else (text, None, new)

    def apply(self, bot, method):
        """A changed copy of the method, or None."""
        if not self.map:
            return None
        update = {}
        if isinstance(method, (SendMessage, EditMessageText)):
            done = self._text(bot, method.text, method.parse_mode, method.entities)
            if done:
                update.update(text=done[0], parse_mode=done[1], entities=done[2])
        if isinstance(method, SendPoll):
            done = self._text(bot, method.question, method.question_parse_mode, method.question_entities)
            if done:
                update.update(question=done[0], question_parse_mode=done[1], question_entities=done[2])
            if method.explanation:
                done = self._text(bot, method.explanation, method.explanation_parse_mode, method.explanation_entities)
                if done:
                    update.update(explanation=done[0], explanation_parse_mode=done[1], explanation_entities=done[2])
            options, changed = [], False
            for o in method.options:
                o = InputPollOption(text=o) if isinstance(o, str) else (
                    InputPollOption(**o) if isinstance(o, dict) else o)
                done = None if o.text_parse_mode or o.text_entities else self.map.entities(o.text)
                if done:
                    o, changed = o.model_copy(update=dict(text_entities=done)), True
                options.append(o)
            if changed:
                update['options'] = options
        if isinstance(method, (SendMessage, EditMessageText, SendPoll, EditMessageReplyMarkup)):
            markup = self.map.markup(method.reply_markup)
            if markup is not method.reply_markup:
                update['reply_markup'] = markup
        return method.model_copy(update=update) if update else None

    async def __call__(self, make_request, bot, method):
        changed = self.apply(bot, method)
        if changed is None:
            return await make_request(bot, method)
        try:
            return await make_request(bot, changed)
        except TelegramBadRequest as error:
            logging.warning('Telegram refused premium emoji, sending ordinary emoji instead: %s', error)
            return await make_request(bot, method)
