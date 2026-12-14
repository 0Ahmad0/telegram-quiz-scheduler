"""Optional AI helpers: quiz drafting (Gemini or on-device Ollama) and time parsing (Gemini).

Speed notes:
- One shared HTTP session per provider, so TLS/VPN handshakes happen once, not per request.
- Fast models with low thinking by default; thinking tokens count against maxOutputTokens,
  so the budget is roomy enough that JSON is never cut in half.
- The bot runs these calls in background tasks, so Telegram updates keep flowing meanwhile.
"""
import asyncio
import html
import json
import re
from dataclasses import dataclass
from datetime import date

import aiohttp

URL = 'http://127.0.0.1:11434/api/chat'
MODEL = 'qwen2.5:7b'
GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
GEMINI_DEFAULT_MODEL = 'gemini-3.8-flash'           # quiz drafting: accurate, fast with low thinking
GEMINI_DEFAULT_FAST_MODEL = 'gemini-3.5-flash-lite'  # time parsing: tiny task, fastest model
HISTORY_TURNS = 6
LIMITS = {'question': 300, 'option': 100, 'explanation': 200, 'code': 1500}  # poll limits; code goes in its own message

SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['question', 'code', 'options', 'correct', 'explanation'],
    'properties': {
        'question': {'type': 'string', 'minLength': 1, 'maxLength': 300},
        'code': {'type': 'string', 'maxLength': 1500,
                 'description': 'Code the question is about (any programming language), with real line breaks and indentation; empty if none'},
        'options': {'type': 'array', 'minItems': 3, 'maxItems': 3,
                    'items': {'type': 'string', 'minLength': 1, 'maxLength': 100}},
        'correct': {'type': 'integer', 'enum': [0, 1, 2]},
        'explanation': {'type': 'string', 'minLength': 1, 'maxLength': 200},
    },
}
TIME_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['ok', 'date', 'times', 'note'],
    'properties': {
        'ok': {'type': 'boolean'},
        'date': {'type': 'string', 'description': 'YYYY-MM-DD, or empty when ok is false'},
        'times': {'type': 'array', 'maxItems': 4, 'items': {'type': 'string', 'description': 'HH:MM 24-hour'}},
        'note': {'type': 'string', 'description': 'Short reason in the user language when ok is false, else empty'},
    },
}


class GenerationError(Exception):
    """kind: failed, auth, quota, rate, network, location, model, busy, invalid, unclear."""

    def __init__(self, message, kind='failed', retry_after=None, note=''):
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after
        self.note = note


def text_units(value):
    return len(value.encode('utf-16-le')) // 2  # Telegram counts UTF-16 code units


def clean_text(value, limit, lines=None, field='text'):
    if not isinstance(value, str):
        raise ValueError(f'{field} must be text')
    value = value.replace('\r\n', '\n').strip()
    if not value:
        raise ValueError(f'{field} is empty')
    if text_units(value) > limit:
        raise ValueError(f'{field} is {text_units(value)} characters; the limit is {limit}')
    if re.search(r'[\x00-\x08\x0b-\x1f\x7f-\x9f]', value):
        raise ValueError(f'{field} has control characters')
    if lines is not None and value.count('\n') > lines:
        raise ValueError(f'{field} has more than {lines} line breaks')
    return value


def clean_options(options):
    if not isinstance(options, list) or len(options) != 3:
        raise ValueError('Expected exactly three options')
    options = [clean_text(x, LIMITS['option'], 0, f'option {i + 1}') for i, x in enumerate(options)]
    if len({' '.join(x.split()).casefold() for x in options}) != 3:
        raise ValueError('Options must be distinct')
    return options


CODE_LINE = re.compile(
    # C / C++ / Java / C# / JS / Go / Rust / PHP
    r'^\s*(#\s*include|using\s|int\s|void\s|char\s|bool\s|double\s|float\s|long\s|auto\s|'
    r'const\s|class\s|struct\s|template|return\b|for\s*\(|while\s*\(|if\s*\(|else\b|'
    r'switch\s*\(|case\s|cout|cin|std::|[{}]|//|/\*|\*/|printf|System\.|public\s|private\s|static\s|'
    r'let\s|var\s|function\b|console\.|fn\s|func\s|package\s|import\s|<\?php|echo\s|\$[A-Za-z_]'
    # Python
    r'|def\s|elif\b|except\b|try\s*:|with\s|lambda\b|print\s*\(|from\s+[A-Za-z_.]+\s+import\s'
    r'|for\s+[A-Za-z_][A-Za-z0-9_, ]*\s+in\s|while\s.*:\s*$|if\s.*:\s*$|else\s*:'
    # assignment to an ASCII name, e.g. "x = 5" or "nums[0] += 1"
    r'|[A-Za-z_][A-Za-z0-9_.\[\]]*\s*[-+*/%]?=\s*\S)'
    r'|[;{}]\s*$'
    r'|^(\t| {2,})\S')  # indented line


def clean_code(value):
    """Code keeps its line breaks and indentation (tabs become 4 spaces)."""
    if not isinstance(value, str):
        raise ValueError('code must be text')
    value = '\n'.join(line.rstrip() for line in value.replace('\r\n', '\n').replace('\t', '    ').split('\n'))
    value = value.strip('\n')
    if not value.strip():
        return ''
    if text_units(value) > LIMITS['code']:
        raise ValueError(f'code is {text_units(value)} characters; the limit is {LIMITS["code"]}')
    if re.search(r'[\x00-\x08\x0b-\x1f\x7f-\x9f]', value):
        raise ValueError('code has control characters')
    return value


def split_code(text):
    """Split a typed question into (question, code).

    Accepts a ``` fenced block, or plain code lines under/around the question text.
    A one-line paste that contains #include is split at #include.
    """
    text = text.replace('\r\n', '\n').strip()
    fence = re.search(r'```[a-zA-Z+]*\n?(.*?)```', text, re.S)
    if fence:
        question = (text[:fence.start()] + '\n' + text[fence.end():]).strip()
        return question, fence.group(1)
    lines = text.split('\n')
    marks = [i for i, line in enumerate(lines) if CODE_LINE.search(line)]
    if len(lines) > 1 and marks:
        first, last = marks[0], marks[-1]
        question = '\n'.join(lines[:first] + lines[last + 1:]).strip()
        return question, '\n'.join(lines[first:last + 1])
    if len(lines) == 1 and '#include' in text:
        at = text.index('#include')
        return text[:at].strip(), text[at:]
    return text, ''


OPTION_LABELS = (('a', 'b', 'c'), ('1', '2', '3'), ('أ', 'ب', 'ج'))


def split_options(text):
    """Typed options: one per line. Blank lines are ignored, and labels like 'A)', '1.', 'أ-' are removed
    when all three lines carry them in order, so the poll does not show 'A) A) ...'."""
    lines = [line.strip() for line in text.replace('\r\n', '\n').split('\n') if line.strip()]
    lines = [re.sub(r'^[-•*]\s+', '', line) for line in lines]
    if len(lines) == 3:
        found = [re.match(r'^\(?([A-Ca-c1-3أبج])\s*[).:\-]\s*(\S.*)$', line) for line in lines]
        if all(found) and tuple(m.group(1).lower() for m in found) in OPTION_LABELS:
            lines = [m.group(2) for m in found]
    return lines


def load_json(text):
    """Parse a model reply that may be wrapped in ```json fences or have words around the object."""
    text = (text or '').strip()
    fence = re.fullmatch(r'```[a-zA-Z]*\s*(.*?)\s*```', text, re.S)
    if fence:
        text = fence.group(1)
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find('{'), text.rfind('}')
        if 0 <= start < end:
            return json.loads(text[start:end + 1])
        raise


def tidy_ai_text(value):
    """Polls show text as typed: drop Markdown bold and turn `code` into "code"."""
    if not isinstance(value, str):
        return value
    value = re.sub(r'\*\*(.+?)\*\*|__(.+?)__', lambda m: m.group(1) or m.group(2), value)
    return re.sub(r'`([^`\n]+)`', r'"\1"', value)


def tidy_ai_code(value):
    """Undo the usual ways a model mangles code: ``` fences, literal \\n, and HTML entities."""
    if not isinstance(value, str):
        return value
    value = value.strip('\n')
    fence = re.fullmatch(r'\s*```[a-zA-Z+#]*[ \t]*\n?(.*?)\n?```\s*', value, re.S)
    if fence:
        value = fence.group(1)
    if '\n' not in value and '\\n' in value:
        value = value.replace('\\r\\n', '\n').replace('\\n', '\n').replace('\\t', '\t')
    if re.search(r'&(lt|gt|amp|quot|#39);', value):
        value = html.unescape(value)
    return value


def validate(value):
    if not isinstance(value, dict) or not set(SCHEMA['required']) - {'code'} <= set(value) <= set(SCHEMA['properties']):
        raise ValueError('Unexpected quiz shape')
    correct = value['correct']
    if type(correct) is not int or correct not in (0, 1, 2):
        raise ValueError('correct must be 0, 1 or 2')
    question, code = tidy_ai_text(value['question']), tidy_ai_code(value.get('code') or '')
    if isinstance(question, str) and not (isinstance(code, str) and code.strip()):
        question, code = split_code(question)  # code left inside the question would show on one line
    return dict(question=clean_text(question or '?', LIMITS['question'], field='question'),
                code=clean_code(code),
                options=clean_options([tidy_ai_text(x) for x in value['options']]
                                      if isinstance(value['options'], list) else value['options']),
                correct=correct,
                explanation=clean_text(tidy_ai_text(value['explanation']), LIMITS['explanation'], 2, 'explanation'))


def system_prompt(language, course_context=''):
    prompt = (
        'You write educational multiple-choice quiz questions for a Telegram group, on any subject the user asks for '
        '(for example languages, math, science, history, religion or programming). '
        'Take the subject, level and style from the user\'s message and the context below. '
        'Return exactly one quiz as JSON matching the schema. '
        'The user writes in Arabic (often Syrian/Levantine dialect) or English. Read the whole message: '
        'it may give a topic, a difficulty, a text or code snippet to ask about, a specific mistake to test, or refer to '
        'earlier questions in this conversation (e.g. "same idea but harder", "another one on the same topic"). '
        'Follow those wishes; never repeat a question you already wrote in this conversation. '
        'Use three distinct options with exactly one correct answer; correct is the zero-based option index. '
        'Make the wrong options plausible, typical learner mistakes. '
        'Only a question about programming needs code. Put any code in the code field, never in the question: '
        'write it as real multi-line code with '
        'normal indentation and line breaks, no Markdown fences. The bot sends the code as its own formatted '
        'message right above the poll, so the question should refer to it (e.g. "the code above"). '
        'Use an empty code field when the question has no code. '
        'Hard limits in characters: question 300, code 1500 (keep it short, about 15 lines), each option 100, '
        'explanation 200 with at most two line breaks. Plain text only, no links. '
        'Verify the answer carefully; for code, trace it step by step and avoid undefined or implementation-defined '
        'behavior unless that is the tested concept. Use well-established facts only. '
        'Output language for question, options and explanation: '
        + ('English.' if language == 'en' else 'Arabic (code stays in its programming language).')
    )
    if course_context:
        prompt += ' Context from the quiz owner: ' + course_context
    return prompt


def time_prompt(now, zone_key):
    return (
        "Convert the quiz owner's scheduling request (Arabic, often Syrian dialect, or English) into one start date and "
        '1 to 4 distinct daily clock times for posting quiz polls. '
        f'Now it is {now:%A} {now:%Y-%m-%d} {now:%H:%M} in {zone_key}. '
        'Return date as YYYY-MM-DD and times as 24-hour HH:MM. '
        'Dialect hints: بكرا/بكرة = tomorrow, بعد بكرا = day after tomorrow, اليوم/هلق = today, '
        'الصبح = morning, الضهر = around 12-13, العصر = afternoon, المسا/بالليل = evening, '
        'ونص = :30, وربع = :15, إلا ربع = :45 of the previous hour. '
        'An hour from 1 to 7 with no part of day means PM; 8 to 11 means AM; 12 means noon. '
        'Weekday names mean the next such day. If no date is given, use today when every time is still ahead, '
        'else tomorrow. '
        'If the text does not contain a usable time, set ok false, date "", times [], and give a one-line reason '
        'in note, in the language of the request.'
    )


def thinking_config(model, level):
    """Gemini 2.5 uses thinkingBudget; Gemini 3+ uses thinkingLevel. 'default' means the model's own default."""
    if not level or level == 'default':
        return None
    if model.startswith('gemini-2.5'):
        if 'flash-lite' in model:
            return None  # no thinking by default
        if 'flash' in model:
            return {'thinkingBudget': 0}
        return {'thinkingBudget': 128}  # 2.5 Pro cannot turn thinking off
    if 'flash-lite' in model:
        return {'thinkingLevel': 'minimal'}
    return {'thinkingLevel': level}


def classify(status, body):
    """Map a Gemini HTTP error to a GenerationError the bot can explain in plain words."""
    err = body.get('error') if isinstance(body, dict) else None
    err = err if isinstance(err, dict) else {}
    message = str(err.get('message', ''))
    lowered = message.lower()
    details = [d for d in err.get('details') or [] if isinstance(d, dict)]
    reasons = {str(d.get('reason', '')) for d in details}
    if 'API_KEY_INVALID' in reasons or 'api key not valid' in lowered or 'api key expired' in lowered or status == 401:
        return GenerationError('Gemini API key rejected', 'auth')
    if 'location is not supported' in lowered or ('region' in lowered and status in (400, 403)):
        return GenerationError('Gemini is not available from this location', 'location')
    if status == 403:
        return GenerationError('Gemini API key has no access', 'auth')
    if status == 429:
        retry, daily = None, False
        for d in details:
            delay = d.get('retryDelay')
            if isinstance(delay, str) and re.fullmatch(r'[0-9]+(\.[0-9]+)?s', delay):
                retry = max(1, round(float(delay[:-1])))
            for v in d.get('violations') or []:
                if isinstance(v, dict) and 'PerDay' in str(v.get('quotaId', '')):
                    daily = True
        if daily or (retry is None and 'quota' in lowered):
            return GenerationError('Gemini daily quota used up', 'quota')
        return GenerationError('Gemini rate limit', 'rate', retry_after=retry or 60)
    if status == 404:
        return GenerationError('Gemini model not found', 'model')
    if status in (500, 502, 503, 504):
        return GenerationError('Gemini is overloaded', 'busy')
    return GenerationError(f'Gemini error {status}', 'failed')


async def _read_json(response, cap=262144):
    raw = bytearray()
    async for chunk in response.content.iter_chunked(8192):
        raw.extend(chunk)
        if len(raw) > cap:
            raise GenerationError('Response too large', 'invalid')
    try:
        return json.loads(raw)
    except ValueError:
        return {}


class Gemini:
    def __init__(self, api_key, model=GEMINI_DEFAULT_MODEL, fast_model=GEMINI_DEFAULT_FAST_MODEL,
                 thinking='low', proxy=None, timeout=40, course_context=''):
        self.api_key, self.model, self.fast_model = api_key, model, fast_model
        self.thinking, self.proxy, self.timeout = thinking, proxy, timeout
        self.course_context = course_context
        self._session = None
        self._no_thinking = set()

    def session(self):
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=self.timeout, connect=10),
                headers={'x-goog-api-key': self.api_key},  # header, never in the URL
                trust_env=False)
        return self._session

    async def close(self):
        if self._session is not None and not self._session.closed:
            await self._session.close()

    async def _post(self, model, payload):
        config = payload['generationConfig']
        thinking = None if model in self._no_thinking else thinking_config(model, self.thinking)
        if thinking:
            config['thinkingConfig'] = thinking
        for attempt in range(2):
            try:
                async with self.session().post(GEMINI_URL.format(model=model), json=payload,
                                               allow_redirects=False, proxy=self.proxy) as response:
                    status = response.status
                    body = await _read_json(response)
            except asyncio.TimeoutError as exc:
                raise GenerationError('Gemini timed out', 'network') from exc
            except aiohttp.ClientError as exc:
                raise GenerationError('Network error', 'network') from exc
            if status == 200:
                return body
            error = classify(status, body)
            message = str((body.get('error') or {}).get('message', '')).lower() if isinstance(body, dict) else ''
            if status == 400 and 'thinking' in message and 'thinkingConfig' in config and attempt == 0:
                self._no_thinking.add(model)  # this model rejects our thinking setting; use its default
                config.pop('thinkingConfig')
                continue
            if error.kind == 'busy' and attempt == 0:
                await asyncio.sleep(1.5)
                continue
            raise error
        raise GenerationError('Gemini unavailable', 'busy')

    @staticmethod
    def _text(output):
        if not isinstance(output, dict):
            raise GenerationError('Empty Gemini response', 'invalid')
        feedback = output.get('promptFeedback') or {}
        if feedback.get('blockReason'):
            raise GenerationError('Blocked by Gemini safety filters', 'invalid')
        candidates = output.get('candidates') or []
        if not candidates:
            raise GenerationError('Empty Gemini response', 'invalid')
        first = candidates[0] or {}
        parts = (first.get('content') or {}).get('parts') or []
        text = ''.join(p.get('text', '') for p in parts if isinstance(p, dict) and not p.get('thought'))
        if first.get('finishReason') == 'MAX_TOKENS' and not text.strip().endswith('}'):
            raise GenerationError('Gemini output was cut off', 'invalid')
        return text

    async def quiz(self, idea, language, history=()):
        idea = clean_text(idea, 600, field='idea')
        contents = []
        for turn in list(history)[-HISTORY_TURNS:]:
            contents.append({'role': 'user', 'parts': [{'text': turn['idea']}]})
            contents.append({'role': 'model', 'parts': [{'text': json.dumps(turn['quiz'], ensure_ascii=False)}]})
        contents.append({'role': 'user', 'parts': [{'text': idea}]})
        payload = {
            'systemInstruction': {'parts': [{'text': system_prompt(language, self.course_context)}]},
            'contents': contents,
            'generationConfig': {'responseMimeType': 'application/json', 'responseJsonSchema': SCHEMA,
                                 'maxOutputTokens': 4096},
        }
        text = self._text(await self._post(self.model, payload))
        try:
            return validate(load_json(text))
        except (ValueError, TypeError) as exc:
            # One repair round: tell the model exactly what was wrong instead of failing.
            contents += [{'role': 'model', 'parts': [{'text': text[:4000] or '{}'}]},
                         {'role': 'user', 'parts': [{'text': f'That JSON was rejected: {exc}. '
                                                             'Return the corrected quiz only.'}]}]
            text = self._text(await self._post(self.model, payload))
            try:
                return validate(load_json(text))
            except (ValueError, TypeError) as exc2:
                raise GenerationError('Invalid quiz from Gemini', 'invalid') from exc2

    async def parse_times(self, request, now, zone_key):
        request = clean_text(request, 300, 2, 'request')
        payload = {
            'systemInstruction': {'parts': [{'text': time_prompt(now, zone_key)}]},
            'contents': [{'role': 'user', 'parts': [{'text': request}]}],
            'generationConfig': {'responseMimeType': 'application/json', 'responseJsonSchema': TIME_SCHEMA,
                                 'maxOutputTokens': 1024},
        }
        text = self._text(await self._post(self.fast_model, payload))
        try:
            value = load_json(text)
        except ValueError as exc:
            raise GenerationError('Unreadable time reply', 'unclear') from exc
        return check_times(value)


def check_times(value):
    """Validate Gemini's time JSON. Returns (YYYY-MM-DD, sorted HH:MM list) or raises 'unclear'."""
    if not isinstance(value, dict):
        raise GenerationError('Unreadable time reply', 'unclear')
    note = value.get('note') if isinstance(value.get('note'), str) else ''
    note = re.sub(r'[\x00-\x1f\x7f]', ' ', note)[:150]
    day, times = value.get('date'), value.get('times')
    if (value.get('ok') is not True or not isinstance(day, str) or not isinstance(times, list)
            or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', day)
            or not 1 <= len(times) <= 4
            or any(not isinstance(t, str) or not re.fullmatch(r'([01][0-9]|2[0-3]):[0-5][0-9]', t) for t in times)
            or len(set(times)) != len(times)):
        raise GenerationError('No usable time', 'unclear', note=note)
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise GenerationError('No usable time', 'unclear', note=note) from exc
    return day, sorted(times)


class Ollama:
    def __init__(self, course_context=''):
        self.course_context = course_context
        self._session = None

    async def close(self):
        if self._session is not None and not self._session.closed:
            await self._session.close()

    async def quiz(self, idea, language, history=()):
        idea = clean_text(idea, 600, field='idea')
        messages = [{'role': 'system', 'content': system_prompt(language, self.course_context)}]
        for turn in list(history)[-HISTORY_TURNS:]:
            messages += [{'role': 'user', 'content': turn['idea']},
                         {'role': 'assistant', 'content': json.dumps(turn['quiz'], ensure_ascii=False)}]
        messages.append({'role': 'user', 'content': idea})
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120), trust_env=False)
        try:
            async with self._session.post(URL, json={
                    'model': MODEL, 'stream': False, 'format': SCHEMA, 'keep_alive': '30m',
                    'options': {'temperature': 0.2, 'num_predict': 768}, 'messages': messages},
                    allow_redirects=False) as response:
                if response.status != 200:
                    raise GenerationError('Local model unavailable', 'failed')
                output = await _read_json(response)
            return validate(load_json(output['message']['content']))
        except GenerationError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
            raise GenerationError('Local model unreachable', 'failed') from exc
        except (ValueError, TypeError, KeyError) as exc:
            raise GenerationError('Invalid quiz from local model', 'invalid') from exc


@dataclass
class AISetup:
    drafter: object = None      # has async quiz(idea, language, history)
    provider: str = 'ollama'
    timer: object = None        # Gemini client for parse_times, when GEMINI_API_KEY is set

    async def close(self):
        for client in {id(x): x for x in (self.drafter, self.timer) if x is not None}.values():
            await client.close()


def _model(env, key, default):
    value = env.get(key, '').strip() or default
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{0,63}', value):
        raise ValueError(f'invalid {key}')
    return value


def make_ai(env):
    """Build AI clients from the local .env. Raises ValueError on a bad setting."""
    provider = env.get('AI_PROVIDER', 'ollama').strip().lower() or 'ollama'
    if provider not in ('ollama', 'gemini'):
        raise ValueError('unknown provider')
    context = re.sub(r'[\x00-\x1f\x7f]', ' ', env.get('COURSE_CONTEXT', '')).strip()[:500]
    thinking = env.get('GEMINI_THINKING', 'low').strip().lower() or 'low'
    if thinking not in ('minimal', 'low', 'medium', 'high', 'default'):
        raise ValueError('invalid GEMINI_THINKING')
    proxy = env.get('GEMINI_PROXY', '').strip() or None
    if proxy and not re.fullmatch(r'https?://\S+', proxy):
        raise ValueError('invalid GEMINI_PROXY')
    key = env.get('GEMINI_API_KEY', '').strip()
    gemini = None
    if key:
        gemini = Gemini(key, _model(env, 'GEMINI_MODEL', GEMINI_DEFAULT_MODEL),
                        _model(env, 'GEMINI_FAST_MODEL', GEMINI_DEFAULT_FAST_MODEL),
                        thinking, proxy, course_context=context)
    if provider == 'gemini':
        return AISetup(gemini, 'gemini', gemini)
    local = Ollama(context) if env.get('ENABLE_LOCAL_AI', 'false').lower() == 'true' else None
    return AISetup(local, 'ollama', gemini)
