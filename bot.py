"""Telegram quiz builder for any subject: drafts in private, native quiz polls in any group the bot is added to."""
import asyncio
import json
import logging
import os
import re
import secrets
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path
from time import monotonic, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import ChatMemberUpdated, ErrorEvent, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.token import TokenValidationError

from quiz_ai import HISTORY_TURNS, AISetup, GenerationError, clean_code, clean_options, clean_text, make_ai, split_code
from quiz_schedule import (MAX_BATCH, SLOTS, code_html, display_time, group_ok, make_plan, only_instance, post_quiz,
                           reserved, restore, send_due, snapshot)

BASE_DIR = Path(__file__).resolve().parent
SITE = 'https://ahmadalhariri.dev/'
TEXT = {
    'welcome': ('بوت الكويزات', 'Quiz Bot'),
    'language': ('🌐 اللغة', '🌐 Language'),
    'developer': ('👨‍💻 المطوّر', '👨‍💻 Developer'),
    'bio': ('أحمد الحريري، مهندس برمجيات ومطوّر تطبيقات موبايل. من مهاراته Flutter وC++.', 'Ahmad Alhariri, software engineer and mobile app developer. Skills include Flutter and C++.'),
    'site': ('الموقع', 'Website'),
    'student': ('الكويزات بينزلها صاحب البوت بالغروب. هون فيك تغيّر اللغة وتشوف معلومات المطوّر.', 'The bot owner posts quizzes in the group. Here you can switch language or view developer info.'),
    'new': ('✍️ اكتب سؤال جديد بإيدك', '✍️ Write a new quiz'),
    'draft': ('📝 شوف آخر سؤال جهّزته', '📝 View my current draft'),
    'back': ('⬅ رجوع للقائمة', '⬅ Back to menu'),
    'stop': ('✖️ وقّف وارجع', '✖️ Stop and go back'),
    'stopped': ('وقّفت التحرير. المسودّة المحفوظة بعدها موجودة إذا في مسودّة.', 'Editing stopped. Any saved draft is still there.'),
    'replace': ('إذا كمّلت وحفظت سؤال جديد، رح يحل محل مسودّتك الحالية.', 'Saving a new quiz replaces your current draft.'),
    'question': ('ابعت نص السؤال. إذا فيه كود، حطه تحت السؤال بأسطره متل ما هو. البوت بيبعت الكود برسالة لحاله مرتّبة فوق التصويت.\n(السؤال لحد ٣٠٠ حرف، والكود لحد ١٥٠٠)', 'Send the question. If it has code, put the code under it on its own lines. The bot sends the code as its own formatted message above the poll.\n(Question up to 300 characters, code up to 1500.)'),
    'options': ('ابعت ٣ خيارات مختلفة، كل خيار بسطر لحاله (١٠٠ حرف كحد أقصى لكل خيار).', 'Send 3 different options, one per line (up to 100 characters each).'),
    'correct': ('كبّس على حرف الجواب الصح:', 'Tap the letter of the correct answer:'),
    'explanation': ('ابعت شرح قصير بيطلع للأعضاء بعد ما يجاوبوا (٢٠٠ حرف وبحد أقصى نزولين للسطر)، أو كبّس «بلا شرح».', 'Send a short explanation members see after answering (up to 200 characters and two line breaks), or tap No explanation.'),
    'skip': ('⏭ بلا شرح', '⏭ No explanation'),
    'idea': ('✨ خلّي الذكاء الاصطناعي يكتب سؤال', '✨ Let AI write a quiz'),
    'idea_input': ('ابعت فكرة سؤال بأي مادة بحد أقصى ٦٠٠ حرف. اللغة حسب إعداد البوت. تيليغرام بينقل رسالتك متل أي رسالة للبوت؛ التوليد بيشتغل على كمبيوترك.', 'Send a quiz idea on any subject in up to 600 characters. Output follows your selected language. Telegram carries your message as usual; generation runs on your computer.'),
    'idea_wait': ('عم جهّز مسودّة محلياً. ممكن تاخد شوي حسب جهازك.', 'Drafting on your computer. This may take a moment.'),
    'idea_error': ('ما طلع سؤال صالح. تأكّد إن Ollama والموديل شغّالين، وبعدها جرّب فكرة أوضح، أو اكتب السؤال بإيدك.', 'No valid draft came back. Check Ollama and the model, then try a clearer idea or write the quiz manually.'),
    'idea_input_gemini': ('ابعت فكرة سؤال بأي مادة بحد أقصى ٦٠٠ حرف. اللغة حسب إعداد البوت. تيليغرام بينقل رسالتك متل أي رسالة للبوت؛ الفكرة وتعليمات الصياغة بينبعتوا لـ Google (Gemini) لتحضير المسودّة.', 'Send a quiz idea on any subject in up to 600 characters. Output follows your selected language. Telegram carries your message as usual; the idea and drafting instructions go to Google (Gemini) to prepare the draft.'),
    'idea_wait_gemini': ('عم جهّز مسودّة عبر Gemini. ممكن تاخد لحظات.', 'Drafting with Gemini. This may take a few seconds.'),
    'idea_error_gemini': ('ما طلع سؤال صالح من Gemini. جرّب فكرة أوضح، أو راجع إعدادات المفتاح والموديل، أو اكتب السؤال بإيدك.', 'No valid draft came back from Gemini. Try a clearer idea, check the key and model settings, or write the quiz manually.'),
    'ai_review': ('اقتراح من الذكاء الاصطناعي. دقّق السؤال والجواب والشرح قبل النشر.', 'AI suggestion. Check the question, answer, and explanation before publishing.'),
    'edit': ('✏️ عدّل هالسؤال', '✏️ Edit this quiz'),
    'keep': ('↩️ خلّي القديم متل ما هو', '↩️ Keep the current text'),
    'add_batch': ('🗂 ضيفه لقائمة الجدولة', '🗂 Add to the scheduling list'),
    'batch': ('🗂 قائمة الجدولة (أسئلة بتنزل بمواعيد)', '🗂 Scheduling list'),
    'queue': ('🗓 شو مجدول وإيمتى', '🗓 What is scheduled'),
    'added': ('انضاف السؤال لقائمة الجدولة.', 'Added to the scheduling list.'),
    'batch_full': ('هالسؤال موجود بالقائمة، أو القائمة وصلت للحد (١٠).', 'Already on the list, or the list is full (10).'),
    'no_batch': ('قائمة الجدولة فاضية. جهّز سؤال، وبعدين كبّس «ضيفه لقائمة الجدولة».', 'The scheduling list is empty. Prepare a quiz, then tap Add to the scheduling list.'),
    'remove': ('🗑 شيل السؤال {n} من القائمة', '🗑 Remove quiz {n}'),
    'plan_error': ('اختار تاريخ وساعات مستقبلية وصالحة. استعمل YYYY-MM-DD وبعده أوقات HH:MM مختلفة. الساعة المكررة أو الناقصة عند تغيير التوقيت ما بتنقبل.', 'Use a valid future date (YYYY-MM-DD) and distinct times (HH:MM). Ambiguous or nonexistent daylight-saving times are not accepted.'),
    'plan_head': ('راجع الأسئلة بالترتيب والمواعيد قبل التأكيد. الوجهة: {title}.', 'Review the ordered questions and exact times before confirming. Destination: {title}.'),
    'plan_confirm': ('✅ ثبّت المواعيد', '✅ Save these times'),
    'plan_done': ('تثبّتت {n} مواعيد. فيك تراجعها أو تلغيها من «المواعيد».', '{n} quiz times saved. Review or cancel them in Scheduled quizzes.'),
    'plan_status': ('الحالة: {status}', 'Status: {status}'),
    'no_queue': ('ما في مواعيد مسجّلة.', 'No scheduled quizzes yet.'),
    'queue_cancel': ('🗑 ألغِ هالموعد', '🗑 Cancel this time'),
    'queue_again': ('🔁 رجّعه لقائمة الجدولة', '🔁 Put it back on the scheduling list'),
    'queue_cancelled': ('انلغى هالموعد.', 'This time was canceled.'),
    'next_page': ('التالي', 'Next'),
    'prev_page': ('السابق', 'Previous'),
    'zone_error': ('الجدولة مو مفعّلة. اضبط QUIZ_TIMEZONE بملف .env وأعد التشغيل.', 'Scheduling is off. Set QUIZ_TIMEZONE in .env and restart.'),
    'empty': ('ما في مسودّة محفوظة.', 'No saved draft.'),
    'saved': ('مسودّة محفوظة. هيك رح يطلع التصويت، بدون ترجمة تلقائية.', 'Saved draft. This is how the poll will read, with no automatic translation.'),
    'confirm': ('✅ ابعته هلق', '✅ Send it now'),
    'check': ('رح ينبعت لـ: {title}. تأكّد من الاسم قبل ما تكبس «ابعته هلق».', 'Sending to: {title}. Check the name before tapping Send it now.'),
    'offline': ('ما فيني أتأكد من الغروب. شيّك الآيدي وإن البوت عضو.', 'Could not verify the group. Check its ID and the bot membership.'),
    'old': ('هالزر انتهت صلاحيته. افتح القائمة من /start.', 'This button is stale. Open the menu with /start.'),
    'denied': ('هالزر لصاحب البوت بس.', 'This control is for the bot owner only.'),
    'sent': ('نزل الكويز بـ {title} ✅', 'Quiz posted to {title} ✅'),
    'rejected': ('تيليغرام رفض النشر. شيّك إذن إرسال التصويتات.', 'Telegram rejected the poll. Check permission to send polls.'),
    'uncertain': ('النشر ما تأكّد. شيّك الغروب؛ إذا ما نزل، فيك تبعته مرة تانية من «شوف آخر سؤال جهّزته».', 'The send could not be confirmed. Check the group; if it is not there, send it again from your draft.'),
    'topic': ('التوبيك', 'Topic'),
    'busy': ('في نشر شغّال. استنى شوي.', 'A publish is in progress. Wait a moment.'),
    'publish': ('📤 ابعته هلق لغروب', '📤 Send it now to a group'),
    'plan_pick': ('📅 كمّل: اختار الغروب والمواعيد', '📅 Next: choose group and times'),
    'pick_group': ('لوين بدك تبعت؟ هي الغروبات اللي البوت موجود فيها:', 'Where to? These are the groups the bot is in:'),
    'no_groups': ('البوت مو موجود بأي غروب لسا. ضيفه لغروب من حسابك (عضو عادي بيكفي، بس لازم الغروب يسمح بالتصويتات) وبيطلع هون تلقائياً. إذا كان مضاف من قبل، ابعت بالغروب /register@{bot}', 'The bot is not in any group yet. Add it to a group from your account (a regular member is enough, but the group must allow polls) and it shows up here. If it was added earlier, send /register@{bot} in that group.'),
    'pick_topic': ('غروب «{title}» فيه مواضيع. اختار الموضوع:', '«{title}» has topics. Choose one:'),
    'general_topic': ('💬 العام (General)', '💬 General'),
    'topic_hint': ('ما لقيت الموضوع؟ ادخل عليه بالغروب وابعت /here@{bot} وبيطلع هون.', 'Topic missing? Open it in the group and send /here@{bot}.'),
    'visible_warn': ('👁 التصويت ظاهر: أعضاء الغروب رح يشوفوا مين صوّت وشو اختار. إذا بدك ما حدا يعرف، كبّس «خليه مجهول» قبل التأكيد.', '👁 Visible poll: group members will see who voted and what they chose. Tap Make anonymous before confirming if you prefer.'),
    'anon_note': ('🕶 التصويت مجهول: ما حدا بيشوف مين صوّت.', '🕶 Anonymous poll: nobody sees who voted.'),
    'make_anon': ('🕶 خليه مجهول', '🕶 Make anonymous'),
    'make_visible': ('👁 خليه ظاهر', '👁 Make visible'),
    'when_date': ('الوجهة: {title}\nعدد الأسئلة: {n}\nالتوقيت: {zone}\n\nاختار يوم البداية. أو ابعت التاريخ والأوقات بسطر واحد، مثلاً:\n{example}', 'Destination: {title}\nQuizzes: {n}\nTimezone: {zone}\n\nChoose the start day, or send the date and times on one line, for example:\n{example}'),
    'when_times': ('يوم البداية: {day}\nاختار من موعد لأربع مواعيد باليوم، وبعدين كبّس «تم».\nالمختار: {picked}', 'Start day: {day}\nPick one to four times a day, then tap Done.\nPicked: {picked}'),
    'none_yet': ('ولا شي', 'none'),
    'times_done': ('✓ تم، شوف التوزيع', '✓ Done, show the plan'),
    'times_max': ('أربع مواعيد باليوم كحد أقصى.', 'Four times a day at most.'),
    'times_empty': ('اختار موعد واحد عالأقل.', 'Pick at least one time.'),
    'change_day': ('⬅ غيّر اليوم', '⬅ Change day'),
    'today': ('اليوم', 'Today'),
    'tomorrow': ('بكرا', 'Tomorrow'),
    'ai_time': ('✍️ اكتب الوقت لـ Gemini', '✍️ Type the time for Gemini'),
    'ai_time_input': ('اكتب الموعد بكلامك، مثلاً: «من بكرا الساعة 8 ونص الصبح و5 المسا». هالنص بينبعت مع تاريخ ووقت هلق لـ Google (Gemini) ليفهم الموعد، وبعدين بتراجع كل شي قبل التأكيد.', 'Describe the time in your own words, e.g. "from tomorrow at 8:30 am and 5 pm". This text and the current date go to Google (Gemini) to read the time; you review everything before confirming.'),
    'ai_time_wait': ('عم افهم الموعد…', 'Reading the time…'),
    'time_need_key': ('هالزر بده مفتاح GEMINI_API_KEY بملف .env. حطه وأعد تشغيل البوت، أو استعمل الأزرار.', 'This needs GEMINI_API_KEY in .env. Add it and restart, or use the buttons.'),
    'time_unclear': ('ما فهمت الموعد من رسالتك. جرّب صيغة أوضح متل «بكرا 8:30 الصبح و5 المسا»، أو استعمل الأزرار.', 'I could not read a time from that. Try something like "tomorrow 8:30 am and 5 pm", or use the buttons.'),
    'try_again': ('✍️ جرّب مرة تانية', '✍️ Try again'),
    'use_buttons': ('📅 اختار بالأزرار', '📅 Use buttons'),
    'plan_spread': ('{n} أسئلة على {k} مواعيد باليوم، يعني {days} يوم.', '{n} quizzes at {k} times a day, so {days} day(s).'),
    'ai_err_auth': ('مفتاح Gemini غلط أو منتهي أو ما إله صلاحية. صحّح GEMINI_API_KEY بملف .env وأعد تشغيل البوت.', 'The Gemini key is wrong, expired or not allowed. Fix GEMINI_API_KEY in .env and restart.'),
    'ai_err_quota': ('خلص رصيد Gemini لليوم. جرّب بكرا، أو كمّل يدوي هلق.', 'Your Gemini quota for today is used up. Try tomorrow, or continue manually.'),
    'ai_err_rate': ('طلبات كتير ورا بعض لـ Gemini. استنى حوالي {sec} ثانية وجرّب.', 'Too many Gemini requests in a row. Wait about {sec} seconds and try again.'),
    'ai_err_network': ('ما قدرت أوصل لـ Gemini (عطل بالشبكة أو الاتصال طوّل كتير). شيّك الإنترنت أو الـ VPN وجرّب كمان مرة.', 'Could not reach Gemini (network problem or timeout). Check your internet or VPN and try again.'),
    'ai_err_location': ('Google رفض الطلب لأنه طالع من منطقة مو مدعومة. لازم الاتصال يطلع من بلد مدعوم، مثلاً عبر VPN أو GEMINI_PROXY.', 'Google refused the request because it comes from an unsupported region. Route it through a supported country, e.g. a VPN or GEMINI_PROXY.'),
    'ai_err_model': ('اسم الموديل بـ .env مو موجود عند Google. خلي GEMINI_MODEL فاضي ليستعمل الافتراضي، أو حط اسم من قائمة النماذج الرسمية.', 'The model name in .env does not exist. Leave GEMINI_MODEL empty for the default, or use a name from the official list.'),
    'ai_err_busy': ('Gemini مضغوط هلق. جرّب بعد شوي.', 'Gemini is overloaded right now. Try again shortly.'),
    'menu_help': ('شو بتعمل الأزرار:\n✍️ اكتب سؤال جديد: بتكتب السؤال والخيارات والجواب بإيدك.\n✨ الذكاء الاصطناعي: بتكتب فكرة وهو بيجهّز سؤال، وإنت بتراجعه.\n📝 آخر سؤال جهّزته: منه بتبعته هلق، أو بتعدّله، أو بتضيفه لقائمة الجدولة.\n🗂 قائمة الجدولة: أسئلة مجمّعة رح تنزل على مواعيد بتختارها.\n🗓 شو مجدول: كل موعد وحالته، وفيك تلغي.', 'What the buttons do:\n✍️ Write a new quiz: type the question, options and answer yourself.\n✨ AI: send an idea and it drafts a quiz for you to review.\n📝 Current draft: send it now, edit it, or add it to the scheduling list.\n🗂 Scheduling list: quizzes that will post at times you choose.\n🗓 What is scheduled: every time and its status; you can cancel.'),
    'draft_help': ('📤 ابعته هلق: بتختار الغروب، وبينزل فوراً بعد التأكيد.\n🗂 ضيفه لقائمة الجدولة: بيستنى مع غيره لحتى تختار مواعيد.\n✏️ عدّل: بتغيّر السؤال أو الكود أو الخيارات أو الشرح.', '📤 Send it now: choose a group; it posts right after you confirm.\n🗂 Add to the scheduling list: it waits with others until you pick times.\n✏️ Edit: change the question, code, options or explanation.'),
    'batch_help': ('هالأسئلة رح تنزل بالترتيب على المواعيد اللي بتختارها. كبّس «كمّل» لتختار الغروب والمواعيد، أو «شيل» لتطلّع سؤال.', 'These quizzes post in order at the times you choose. Tap Next to choose the group and times, or Remove to drop one.'),
    'code_above': ('💻 الكود بينبعت بالغروب برسالة لحاله مرتّبة، والتصويت تحته مباشرة.', '💻 The code is sent as its own formatted message, with the poll right under it.'),
    'code_question': ('شو الجواب الصح عن الكود؟', 'Which answer is right about the code?'),
    'resend': ('🔁 إعادة الإرسال', '🔁 Send it again'),
    'resend_warn': ('⚠️ هالسؤال انبعت قبل (أو مجدول) لـ {title}. إذا كبّست «إعادة الإرسال» رح ينزل مرة تانية.', '⚠️ This quiz was already sent (or is scheduled) to {title}. Tap Send it again to post it again.'),
    'plan_repeat': ('⚠️ {n} من هالأسئلة انبعتوا أو انجدولوا قبل لهالغروب، وإذا ثبّتت رح ينزلوا مرة تانية.', '⚠️ {n} of these quizzes were already sent or scheduled to this group; saving posts them again.'),
    'ctx_reset': ('🧹 انسَ الأسئلة السابقة', '🧹 Forget earlier questions'),
    'ctx_cleared': ('نسيت الأسئلة السابقة. ابعت فكرة جديدة.', 'Earlier questions forgotten. Send a new idea.'),
    'ctx_note': ('متذكّر آخر {n} أسئلة طلعوا من الأفكار، فيك تقول «متل السابق بس أصعب».', 'I remember the last {n} generated questions, so you can say "like the last one but harder".'),
    'unexpected': ('صار خطأ غير متوقع، بس البوت لسا شغّال. افتح القائمة من /start وجرّب.', 'Something unexpected went wrong, but the bot is still running. Open /start and try again.'),
    'group_added': ('انضفت لغروب «{title}» وصار بقائمة الغروبات.', 'Added to «{title}»; it is now in the group list.'),
    'group_foreign': ('حدا مو من المالكين ضافني لغروب «{title}». ما حطيته بالقائمة. إذا بدك ياه، ابعت بالغروب /register@{bot}', 'Someone who is not an owner added me to «{title}». It is not listed. To use it, send /register@{bot} in that group.'),
    'group_left': ('طلعت من غروب «{title}». ما رح ينزل فيه شي، والمواعيد إله رح تتوقف.', 'I left «{title}». Nothing will be posted there and its scheduled quizzes will stop.'),
    'group_registered': ('غروب «{title}» صار بقائمة الغروبات.', '«{title}» is now in the group list.'),
    'topic_registered': ('الموضوع «{name}» بغروب «{title}» صار بالقائمة.', 'Topic «{name}» in «{title}» is now listed.'),
    'topic_outside': ('ابعت /here من جوّا الموضوع نفسه بالغروب.', 'Send /here from inside the topic itself.'),
}
AR_DAYS = ('الإثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد')


def status_text(status, language):
    labels = {
        'queued': ('مجدول', 'Scheduled'), 'sending': ('عم ينرسل', 'Sending'),
        'sent': ('اننشر', 'Posted'), 'missed': ('فات الموعد', 'Missed'),
        'blocked': ('البوت طلع من الغروب أو انشال من القائمة', 'Bot left the group or it was unlisted'),
        'rejected': ('تيليغرام رفض النشر', 'Telegram rejected the poll'),
        'uncertain': ('غير مؤكد، شيّك الغروب', 'Unconfirmed, check the group'),
        'canceled': ('ملغى', 'Canceled'),
    }
    return labels[status][language == 'en']


def load_local_env(base_dir=BASE_DIR):
    env = dict(os.environ)
    path = Path(base_dir) / '.env'
    if path.exists():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            key, sep, value = line.strip().partition('=')
            if sep and not key.startswith('#'):
                env.setdefault(key.strip(), value.strip())
    return env


def group_id(value):
    return int(value) if re.fullmatch(r'-[1-9][0-9]*', value) else None


def seed_groups(env, store):
    """Keep groups from the old fixed setup (TEST_/COURSE_GROUP_ID and topic IDs) in the dynamic list."""
    pairs = [('TEST_GROUP_ID', 'TEST_TOPIC_ID')]
    if env.get('ALLOW_COURSE_PUBLISH', '').lower() == 'true':
        pairs.append(('COURSE_GROUP_ID', 'COURSE_TOPIC_ID'))
    changed = False
    for gkey, tkey in pairs:
        gid = group_id(env.get(gkey, '').strip())
        if gid is None:
            continue
        if str(gid) not in store.data['groups']:
            store.data['groups'][str(gid)] = dict(title='', forum=False, active=True, topics={})
            changed = True
        topic = env.get(tkey, '').strip()
        if re.fullmatch(r'[1-9][0-9]*', topic):
            entry = store.data['groups'][str(gid)]
            if topic not in entry['topics']:
                entry['topics'][topic] = f'#{topic}'
                entry['forum'] = changed = True
    if changed:
        store.save()


def post_key(chat_id, thread_id=None):
    """Dedupe identity: a poll in one topic never collides with the same chat's other topics."""
    return f'{chat_id}:{thread_id or 0}'


def plain(value, limit=64):
    """Group/topic titles come from other people: strip control characters and cap length."""
    return re.sub(r'[\x00-\x1f\x7f]', ' ', value or '').strip()[:limit]


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {'drafts': {}, 'language': {}}
        for key in ('batch', 'queue', 'post_history', 'groups', 'ai_history'):
            self.data.setdefault(key, {})

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(self.path)


def keyboard(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, callback_data=data) for label, data in row] for row in rows if row])


async def keep_typing(bot, chat_id, work):
    """Show 'typing…' while a slow AI call runs."""
    async def pulse():
        while True:
            with suppress(TelegramAPIError, OSError):
                await bot.send_chat_action(chat_id, 'typing')
            await asyncio.sleep(4)
    ticker = asyncio.create_task(pulse())
    try:
        return await work
    finally:
        ticker.cancel()
        with suppress(asyncio.CancelledError):
            await ticker


def build_dispatcher(owner_ids, store, ai=None, zone=None, lock=None, clock=time, bot_username='your_bot'):
    ai = ai or AISetup()
    dp = Dispatcher()
    private = Router(name='private')
    groups_router = Router(name='groups')
    # Menus, answers, and publishing happen in private only; groups get only native polls.
    private.message.filter(F.chat.type == 'private', F.from_user.id == F.chat.id)
    private.callback_query.filter(F.message.chat.type == 'private', F.message.chat.id == F.from_user.id)
    groups_router.message.filter(F.chat.type.in_({'group', 'supergroup'}))
    groups_router.my_chat_member.filter(F.chat.type.in_({'group', 'supergroup'}))
    author = {}
    confirmations = {}
    lock = lock or asyncio.Lock()
    planning = {}
    background = set()
    groups = store.data['groups']

    def lang(user):
        return store.data['language'].get(str(user), 'ar')

    def say(user, key, **args):
        return TEXT[key][lang(user) == 'en'].format(**args)

    def stop_key(user):
        return keyboard([(say(user, 'stop'), 'stop')])

    def reset(user):
        confirmations.pop(user, None)
        planning.pop(user, None)
        author.pop(user, None)

    def spawn(coro):
        task = asyncio.create_task(coro)
        background.add(task)
        task.add_done_callback(background.discard)

    def label_of(user, chat_id, thread_id=None):
        group = groups.get(str(chat_id), {})
        label = group.get('title') or str(chat_id)
        if thread_id is not None:
            label += f' | {say(user, "topic")}: {group.get("topics", {}).get(str(thread_id), f"#{thread_id}")}'
        return label

    def item_title(user, item):
        return label_of(user, item['chat_id'], item.get('thread_id'))

    def history(user):
        return store.data['ai_history'].setdefault(str(user), [])

    def ai_error(user, exc, for_time=False):
        kind = exc.kind
        if kind == 'rate':
            return say(user, 'ai_err_rate', sec=exc.retry_after or 60)
        if kind in ('auth', 'quota', 'network', 'location', 'model', 'busy'):
            return say(user, f'ai_err_{kind}')
        if for_time:
            return say(user, 'time_unclear') + (f'\n\n{exc.note}' if exc.note else '')
        return say(user, 'idea_error_gemini' if ai.provider == 'gemini' else 'idea_error')

    async def notify_owners(sender, key, **args):
        for owner in owner_ids:
            with suppress(TelegramAPIError, OSError):
                await sender.send_message(owner, say(owner, key, **args))

    # ---------- group side: track where the bot is ----------

    def register(chat, active=True):
        entry = groups.setdefault(str(chat.id), dict(title='', forum=False, active=active, topics={}))
        entry['title'] = plain(chat.title) or entry.get('title', '')
        entry['forum'] = bool(getattr(chat, 'is_forum', False)) or entry.get('forum', False)
        entry['active'] = active
        entry.setdefault('topics', {})
        store.save()
        return entry

    @groups_router.my_chat_member()
    async def membership(event: ChatMemberUpdated, bot: Bot):
        new = event.new_chat_member
        inside = new.status in ('member', 'administrator', 'creator') or (
            new.status == 'restricted' and getattr(new, 'is_member', False))
        known = groups.get(str(event.chat.id))
        title = plain(event.chat.title) or str(event.chat.id)
        if inside:
            if event.from_user and event.from_user.id in owner_ids or (known and known.get('active')):
                was_active = bool(known and known.get('active'))
                register(event.chat)
                if not was_active:
                    await notify_owners(bot, 'group_added', title=title)
            else:
                await notify_owners(bot, 'group_foreign', title=title, bot=bot_username)
        elif known and known.get('active'):
            known['active'] = False
            store.save()
            await notify_owners(bot, 'group_left', title=title)

    @groups_router.message(Command('register'))
    async def register_cmd(message, bot: Bot):
        user = message.from_user.id if message.from_user else None
        if user not in owner_ids:
            return
        entry = register(message.chat)
        with suppress(TelegramAPIError, OSError):
            await bot.send_message(user, say(user, 'group_registered', title=entry['title'] or str(message.chat.id)))

    @groups_router.message(Command('here'))
    async def here_cmd(message, bot: Bot, command: CommandObject):
        user = message.from_user.id if message.from_user else None
        if user not in owner_ids:
            return
        thread = message.message_thread_id if message.is_topic_message else None
        if not thread:
            with suppress(TelegramAPIError, OSError):
                await bot.send_message(user, say(user, 'topic_outside'))
            return
        entry = register(message.chat)
        name = plain(command.args, 48) or entry['topics'].get(str(thread)) or f'#{thread}'
        entry['topics'][str(thread)] = name
        entry['forum'] = True
        store.save()
        with suppress(TelegramAPIError, OSError):
            await bot.send_message(user, say(user, 'topic_registered', name=name, title=entry['title'] or str(message.chat.id)))

    @groups_router.message(F.forum_topic_created | F.forum_topic_edited)
    async def topic_changed(message):
        entry = groups.get(str(message.chat.id))
        thread = message.message_thread_id
        if not entry or not thread:
            return
        change = message.forum_topic_created or message.forum_topic_edited
        name = plain(getattr(change, 'name', None), 48)
        if name or str(thread) not in entry['topics']:
            entry['topics'][str(thread)] = name or f'#{thread}'
        entry['forum'] = True
        store.save()

    @groups_router.message(F.migrate_to_chat_id)
    async def migrated(message):
        old = groups.pop(str(message.chat.id), None)
        if old:
            groups[str(message.migrate_to_chat_id)] = old
            for item in store.data['queue'].values():
                if item['chat_id'] == message.chat.id and item['status'] == 'queued':
                    item['chat_id'] = message.migrate_to_chat_id
            store.save()

    # ---------- private side ----------

    async def menu(message, user):
        rows = []
        if user in owner_ids:
            rows.append([(say(user, 'new'), 'new')])
            if ai.drafter is not None:
                rows.append([(say(user, 'idea'), 'idea')])
            rows.append([(say(user, 'draft'), 'draft')])
            if zone is not None or store.data['queue']:
                rows += [[(say(user, 'batch'), 'batch')], [(say(user, 'queue'), 'queue:0')]]
        rows.append([(say(user, 'language'), 'language'), (say(user, 'developer'), 'developer')])
        text = say(user, 'welcome') + '\n\n' + say(user, 'menu_help' if user in owner_ids else 'student')
        await message.answer(text, reply_markup=keyboard(*rows))

    def quiz_text(d, user=None, inline_code=False):
        parts = [d['question']]
        if d.get('code'):
            parts.append(d['code'] if inline_code else say(user, 'code_above'))
        parts += [f'{letter}) {opt}' + (' ✅' if i == d['correct'] else '') for i, (letter, opt) in enumerate(zip('ABC', d['options']))]
        if d['explanation']:
            parts.append('💡 ' + d['explanation'])
        return '\n\n'.join(parts)

    async def send_code(message, d):
        """Show the code the way the group will see it."""
        if d.get('code'):
            await message.answer(code_html(d['code']), parse_mode='HTML')

    async def preview(message, user):
        d = store.data['drafts'].get(str(user))
        rows = []
        if d is None:
            text = say(user, 'empty')
        else:
            parts = [say(user, 'saved')]
            if d.get('ai'):
                parts.append(say(user, 'ai_review'))
            await send_code(message, d)
            text = '\n\n'.join(parts + [quiz_text(d, user), say(user, 'draft_help')])
            rows.append([(say(user, 'publish'), f'pub:{d["id"]}')])
            if zone:
                rows.append([(say(user, 'add_batch'), f'add:{d["id"]}')])
            rows.append([(say(user, 'edit'), f'edit:{d["id"]}')])
        rows.append([(say(user, 'back'), 'menu')])
        await message.answer(text, reply_markup=keyboard(*rows), link_preview_options={'is_disabled': True})

    async def save_draft(message, user, entry, ai_made=False, prior=None):
        reset(user)
        entry.update(id=secrets.token_hex(8), posts=dict(prior['posts']) if prior else {}, ai=ai_made)
        if prior:
            # A queued snapshot remains immutable. Remove the old unscheduled copy from the batch.
            store.data['batch'].get(str(user), {}).pop(prior['id'], None)
        store.data['drafts'][str(user)] = entry
        store.save()
        await preview(message, user)

    async def finish(message, user, explanation):
        entry = author[user]
        prior = entry.get('prior')
        data = {key: entry[key] for key in ('question', 'options', 'correct')}
        data['code'] = entry.get('code', '')
        data['explanation'] = explanation
        await save_draft(message, user, data, bool(prior and prior.get('ai')), prior)

    async def prompt_step(message, user, entry):
        stage, edit = entry['stage'], entry['edit']
        prior = entry.get('prior')
        rows = []
        if stage == 'correct':
            rows.append([(x, f'correct:{edit}:{i}') for i, x in enumerate('ABC')])
        if stage == 'explanation':
            rows.append([(say(user, 'skip'), f'skip:{edit}')])
        if prior and stage in ('question', 'options', 'explanation'):
            rows.append([(say(user, 'keep'), f'keep:{edit}:{stage}')])
        rows.append([(say(user, 'stop'), 'stop')])
        text = say(user, stage)
        if stage == 'correct':
            text += '\n' + '\n'.join(f'{x}) {v}' for x, v in zip('ABC', entry['options']))
        await message.answer(text, reply_markup=keyboard(*rows), link_preview_options={'is_disabled': True})

    def basket(user):
        return store.data['batch'].setdefault(str(user), {})

    async def show_batch(message, user):
        drafts = basket(user)
        more = [(say(user, 'new'), 'new')] + ([(say(user, 'idea'), 'idea')] if ai.drafter is not None else [])
        if not drafts:
            await message.answer(say(user, 'no_batch'), reply_markup=keyboard(more, [(say(user, 'back'), 'menu')]))
            return
        rows = [[(say(user, 'remove', n=n), f'remove:{draft_id}')] for n, draft_id in enumerate(drafts, 1)]
        rows += [[(say(user, 'plan_pick'), 'plan')], more, [(say(user, 'back'), 'menu')]]
        text = (say(user, 'batch') + f' ({len(drafts)}/{MAX_BATCH})\n\n'
                + '\n'.join(f'{i}. {draft["question"]}' + (' 💻' if draft.get('code') else '') for i, draft in enumerate(drafts.values(), 1))
                + '\n\n' + say(user, 'batch_help'))
        await message.answer(text, reply_markup=keyboard(*rows), link_preview_options={'is_disabled': True})

    async def show_queue(message, user, page=0):
        items = sorted(((key, item) for key, item in store.data['queue'].items() if item['owner'] == user),
                       key=lambda x: x[1]['at'], reverse=True)
        if not items:
            await message.answer(say(user, 'no_queue'), reply_markup=keyboard([(say(user, 'back'), 'menu')]))
            return
        page = min(page, (len(items) - 1) // 5)
        rows, lines = [], []
        for i, (key, item) in enumerate(items[page * 5:page * 5 + 5], page * 5 + 1):
            lines.append(f'{i}. {item["when"]} | {item_title(user, item)}\n{item["draft"]["question"]}\n{say(user, "plan_status", status=status_text(item["status"], lang(user)))}')
            rows.append([(f'#{i}', f'job:{key}')])
        nav = []
        if page:
            nav.append((say(user, 'prev_page'), f'queue:{page-1}'))
        if (page + 1) * 5 < len(items):
            nav.append((say(user, 'next_page'), f'queue:{page+1}'))
        rows += [nav, [(say(user, 'back'), 'menu')]]
        await message.answer('\n\n'.join(lines), reply_markup=keyboard(*rows), link_preview_options={'is_disabled': True})

    def state_conflict(user, draft, chat_id, thread_id=None):
        key = post_key(chat_id, thread_id)
        return (key in draft.get('posts', {})
                or reserved(store.data, draft['id'], chat_id, thread_id)
                or any(d.get('id') == draft['id'] and key in d['posts']
                       for d in store.data['drafts'].values())
                or key in store.data['post_history'].get(draft['id'], {}))

    # ----- destination picker (shared by publish-now and batch scheduling) -----

    async def pick_group(message, user, entry):
        active = [(gid, g) for gid, g in groups.items() if g.get('active')]
        if not active:
            await message.answer(say(user, 'no_groups', bot=bot_username), reply_markup=keyboard([(say(user, 'back'), 'menu')]))
            return
        author[user] = entry
        rows = [[(('💬 ' if g.get('forum') else '👥 ') + (g.get('title') or gid), f'g:{entry["flow"]}:{gid}')] for gid, g in active[:30]]
        rows.append([(say(user, 'back'), 'batch' if entry['purpose'] == 'plan' else 'draft')])
        await message.answer(say(user, 'pick_group'), reply_markup=keyboard(*rows))

    async def verify_group(bot, message, user, chat_id):
        """Fresh check right before posting/scheduling; refreshes the title."""
        try:
            chat = await bot.get_chat(chat_id)
            if chat.type not in ('group', 'supergroup') or chat.id != chat_id:
                raise ValueError('not a group')
        except (TelegramForbiddenError, TelegramBadRequest):
            if str(chat_id) in groups:
                groups[str(chat_id)]['active'] = False
                store.save()
            await message.answer(say(user, 'offline'))
            return False
        except (ValueError, TelegramAPIError, OSError):
            await message.answer(say(user, 'offline'))
            return False
        register(chat)
        return True

    async def destination_chosen(message, user, entry, bot):
        if not await verify_group(bot, message, user, entry['chat_id']):
            return
        if entry['purpose'] == 'pub':
            await show_publish(message, user, entry)
        else:
            entry.update(stage='when', anonymous=False, day=None, picks=[])
            await show_dates(message, user, entry)

    def confirm_rows(user, nonce, anonymous, yes_key, toggle, back):
        action = 'settle' if yes_key == 'plan_confirm' else 'confirm'
        return keyboard([(say(user, yes_key), f'{action}:{nonce}')],
                        [(say(user, 'make_visible' if anonymous else 'make_anon'), f'{toggle}:{nonce}')],
                        [(say(user, 'back'), back)])

    def mode_line(user, anonymous):
        return say(user, 'anon_note' if anonymous else 'visible_warn')

    async def show_publish(message, user, entry):
        draft = store.data['drafts'].get(str(user), {})
        chat_id, thread_id = entry['chat_id'], entry['thread_id']
        if draft.get('id') != entry['draft_id']:
            await message.answer(say(user, 'old'))
            return
        again = state_conflict(user, draft, chat_id, thread_id)
        author.pop(user, None)
        nonce = secrets.token_hex(8)
        title = label_of(user, chat_id, thread_id)
        confirmations[user] = dict(nonce=nonce, draft_id=draft['id'], chat_id=chat_id, thread_id=thread_id,
                                   anonymous=False, resend=again, deadline=monotonic() + 180)
        await send_code(message, draft)
        await message.answer(say(user, 'check', title=title) + '\n\n' + quiz_text(draft, user),
                             link_preview_options={'is_disabled': True})
        note = mode_line(user, False)
        if again:
            note = say(user, 'resend_warn', title=title) + '\n\n' + note
        await message.answer(note, reply_markup=confirm_rows(user, nonce, False, 'resend' if again else 'confirm', 'anon', 'draft'))

    def day_label(user, day, today):
        delta = (day - today).days
        name = say(user, 'today') if delta == 0 else say(user, 'tomorrow') if delta == 1 else (
            day.strftime('%a') if lang(user) == 'en' else AR_DAYS[day.weekday()])
        return f'{name} {day.day}/{day.month}'

    async def show_dates(message, user, entry):
        today = datetime.fromtimestamp(clock(), zone).date()
        days = [today + timedelta(days=i) for i in range(7)]
        flow = entry['flow']
        rows = [[(day_label(user, d, today), f'd:{flow}:{d:%Y%m%d}') for d in days[i:i + 2]] for i in range(0, 7, 2)]
        if ai.timer is not None:
            rows.append([(say(user, 'ai_time'), f'gt:{flow}')])
        rows.append([(say(user, 'stop'), 'stop')])
        example = f'{today + timedelta(days=1):%Y-%m-%d} 08:30 17:00'
        await message.answer(say(user, 'when_date', title=label_of(user, entry['chat_id'], entry['thread_id']),
                                 n=len(entry['drafts']), zone=zone.key, example=example), reply_markup=keyboard(*rows))

    def free_slots(entry):
        """Half-hour buttons; on the start day itself only times still ahead."""
        now = clock()
        out = []
        for slot in SLOTS:
            wall = datetime.combine(entry['day'], datetime.strptime(slot, '%H:%M').time()).replace(tzinfo=zone)
            if wall.timestamp() > now + 60:
                out.append(slot)
        return out

    def times_view(user, entry):
        flow = entry['flow']
        buttons = [(('✅ ' if s in entry['picks'] else '') + s, f'h:{flow}:{s.replace(":", "")}') for s in free_slots(entry)]
        rows = [buttons[i:i + 4] for i in range(0, len(buttons), 4)]
        rows.append([(say(user, 'times_done') + f' ({len(entry["picks"])})', f'hd:{flow}'), (say(user, 'change_day'), f'db:{flow}')])
        rows.append([(say(user, 'stop'), 'stop')])
        picked = ', '.join(sorted(entry['picks'])) or say(user, 'none_yet')
        text = say(user, 'when_times', day=f'{entry["day"]:%Y-%m-%d}', picked=picked)
        return text, keyboard(*rows)

    async def show_plan(message, user, entry, day, slots):
        try:
            times = make_plan(day, slots, len(entry['drafts']), zone, clock())
        except (ValueError, OverflowError):
            await message.answer(say(user, 'plan_error'), reply_markup=stop_key(user))
            return
        nonce = secrets.token_hex(8)
        entry['stage'] = 'review'
        repeat = sum(state_conflict(user, d, entry['chat_id'], entry['thread_id']) for d in entry['drafts'])
        planning[user] = dict(nonce=nonce, entry=entry, times=times, repeat=repeat, deadline=monotonic() + 300)
        days = -(-len(times) // len(slots))
        lines = [say(user, 'plan_head', title=label_of(user, entry['chat_id'], entry['thread_id']))
                 + '\n' + say(user, 'plan_spread', n=len(times), k=len(slots), days=days)]
        lines += [f'{i}. {display_time(t, zone)}\n{quiz_text(d, user, inline_code=True)}' for i, (d, t) in enumerate(zip(entry['drafts'], times), 1)]
        for i in range(0, len(lines), 3):
            await message.answer('\n\n'.join(lines[i:i + 3]), link_preview_options={'is_disabled': True})
        note = mode_line(user, entry['anonymous'])
        if repeat:
            note = say(user, 'plan_repeat', n=repeat) + '\n\n' + note
        await message.answer(note,
                             reply_markup=confirm_rows(user, nonce, entry['anonymous'], 'plan_confirm', 'panon', 'batch'))

    # ----- background AI jobs -----

    async def run_idea(message, user, entry, text):
        try:
            draft = await keep_typing(message.bot, message.chat.id, ai.drafter.quiz(text, lang(user), history(user)))
        except GenerationError as exc:
            if author.get(user) is entry:
                entry['stage'] = 'idea'
                await message.answer(ai_error(user, exc), reply_markup=keyboard(
                    [(say(user, 'new'), 'new'), (say(user, 'stop'), 'stop')]))
            return
        except Exception:  # never leave the user hanging
            if author.get(user) is entry:
                entry['stage'] = 'idea'
                await message.answer(say(user, 'unexpected'))
            return
        if author.get(user) is entry:
            turns = history(user)
            turns.append({'idea': text, 'quiz': {k: draft.get(k, '') for k in ('question', 'code', 'options', 'correct', 'explanation')}})
            del turns[:-HISTORY_TURNS]
            await save_draft(message, user, draft, ai_made=True)

    async def run_time(message, user, entry, text):
        retry_rows = keyboard([(say(user, 'try_again'), f'gt:{entry["flow"]}'), (say(user, 'use_buttons'), f'db:{entry["flow"]}')],
                              [(say(user, 'stop'), 'stop')])
        try:
            now = datetime.fromtimestamp(clock(), zone)
            day, slots = await keep_typing(message.bot, message.chat.id, ai.timer.parse_times(text, now, zone.key))
        except GenerationError as exc:
            if author.get(user) is entry:
                entry['stage'] = 'ai_time'
                await message.answer(ai_error(user, exc, for_time=True), reply_markup=retry_rows)
            return
        except Exception:
            if author.get(user) is entry:
                entry['stage'] = 'ai_time'
                await message.answer(say(user, 'unexpected'), reply_markup=retry_rows)
            return
        if author.get(user) is entry:
            await show_plan(message, user, entry, day, slots)

    # ----- handlers -----

    @private.message(CommandStart())
    async def start(message):
        user = message.from_user.id
        reset(user)
        await menu(message, user)

    @private.message(Command('cancel'))
    async def cancel(message):
        user = message.from_user.id
        if user in owner_ids:
            reset(user)
            await message.answer(say(user, 'stopped'))
            await menu(message, user)

    @private.message(F.text)
    async def input_text(message):
        user = message.from_user.id
        if user not in owner_ids or user not in author or message.text.startswith('/'):
            return
        entry = author[user]
        text = message.text.strip()
        stage = entry['stage']
        if stage == 'idea':
            try:
                text = clean_text(text, 600)
            except ValueError:
                await message.answer(say(user, 'idea_input_gemini' if ai.provider == 'gemini' else 'idea_input'), reply_markup=stop_key(user))
                return
            entry['stage'] = 'generating'
            await message.answer(say(user, 'idea_wait_gemini' if ai.provider == 'gemini' else 'idea_wait'))
            spawn(run_idea(message, user, entry, text))
        elif stage == 'ai_time':
            try:
                text = clean_text(text, 300, 2)
            except ValueError:
                await message.answer(say(user, 'time_unclear'))
                return
            entry['stage'] = 'timing'
            await message.answer(say(user, 'ai_time_wait'))
            spawn(run_time(message, user, entry, text))
        elif stage in ('when', 'times'):
            parts = text.split()
            if not 2 <= len(parts) <= 5:
                await message.answer(say(user, 'plan_error'), reply_markup=stop_key(user))
                return
            await show_plan(message, user, entry, parts[0], parts[1:])
        elif stage in ('question', 'options', 'explanation'):
            try:
                if stage == 'question':
                    question, code = split_code(text)
                    entry.update(question=clean_text(question or say(user, 'code_question'), 300),
                                 code=clean_code(code), stage='options')
                elif stage == 'options':
                    entry.update(options=clean_options(text.splitlines()), stage='correct')
                else:
                    await finish(message, user, clean_text(text, 200, 2))
                    return
            except ValueError:
                pass
            await prompt_step(message, user, entry)

    def flow_entry(user, flow, *stages):
        entry = author.get(user)
        if entry and entry.get('flow') == flow and entry.get('stage') in stages:
            return entry
        return None

    @private.callback_query()
    async def callback(cb, bot: Bot):
        user, data, message = cb.from_user.id, cb.data or '', cb.message
        public = {'menu', 'language', 'lang:ar', 'lang:en', 'developer'}
        if data not in public and user not in owner_ids:
            await cb.answer(say(user, 'denied'), show_alert=True)
            return
        if data in {'menu', 'new', 'stop', 'draft', 'idea', 'batch', 'plan'} or data.startswith(('edit:', 'add:', 'pub:', 'queue:')):
            reset(user)
        if data == 'menu':
            await cb.answer()
            await menu(message, user)
        elif data == 'language':
            await cb.answer()
            await message.answer('العربية / English', reply_markup=keyboard([('العربية', 'lang:ar'), ('English', 'lang:en')]))
        elif data in {'lang:ar', 'lang:en'}:
            store.data['language'][str(user)] = data[-2:]
            store.save()
            await cb.answer()
            await menu(message, user)
        elif data == 'developer':
            await cb.answer()
            await message.answer(say(user, 'bio'), reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=say(user, 'site'), url=SITE)],
                [InlineKeyboardButton(text=say(user, 'back'), callback_data='menu')]]))
        elif data in ('new', 'idea'):
            if data == 'idea' and ai.drafter is None:
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            stage = 'question' if data == 'new' else 'idea'
            author[user] = {'stage': stage, 'edit': secrets.token_hex(6)}
            await cb.answer()
            note = say(user, 'replace') + '\n\n' if str(user) in store.data['drafts'] else ''
            if data == 'new':
                await message.answer(note + say(user, 'question'), reply_markup=stop_key(user))
            else:
                text = note + say(user, 'idea_input_gemini' if ai.provider == 'gemini' else 'idea_input')
                rows = [[(say(user, 'stop'), 'stop')]]
                if history(user):
                    text += '\n\n' + say(user, 'ctx_note', n=len(history(user)))
                    rows.insert(0, [(say(user, 'ctx_reset'), 'ctx')])
                await message.answer(text, reply_markup=keyboard(*rows))
        elif data == 'ctx':
            store.data['ai_history'].pop(str(user), None)
            store.save()
            await cb.answer(say(user, 'ctx_cleared'))
        elif result := re.fullmatch(r'edit:([0-9a-f]{16})', data):
            prior = store.data['drafts'].get(str(user))
            if not prior or prior['id'] != result.group(1):
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            entry = dict(stage='question', edit=secrets.token_hex(6), prior=prior)
            author[user] = entry
            await cb.answer()
            await prompt_step(message, user, entry)
        elif result := re.fullmatch(r'keep:([0-9a-f]{12}):(question|options|explanation)', data):
            edit, stage = result.groups()
            entry = author.get(user, {})
            if entry.get('stage') != stage or entry.get('edit') != edit or not entry.get('prior'):
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            await cb.answer()
            if stage == 'explanation':
                await finish(message, user, entry['prior']['explanation'])
            else:
                entry[stage] = entry['prior'][stage]
                if stage == 'question':
                    entry['code'] = entry['prior'].get('code', '')
                entry['stage'] = {'question': 'options', 'options': 'correct'}[stage]
                await prompt_step(message, user, entry)
        elif data == 'stop':
            await cb.answer()
            await message.answer(say(user, 'stopped'))
            await menu(message, user)
        elif data == 'draft':
            await cb.answer()
            await preview(message, user)
        elif result := re.fullmatch(r'correct:([0-9a-f]{12}):([0-2])|skip:([0-9a-f]{12})', data):
            entry = author.get(user, {})
            edit, chosen, skip = result.groups()
            if edit == entry.get('edit') and entry.get('stage') == 'correct':
                entry.update(correct=int(chosen), stage='explanation')
                await cb.answer()
                await prompt_step(message, user, entry)
            elif skip == entry.get('edit') and entry.get('stage') == 'explanation':
                await cb.answer()
                await finish(message, user, '')
            else:
                await cb.answer(say(user, 'old'), show_alert=True)
        elif data == 'batch':
            await cb.answer()
            if zone is None:
                await message.answer(say(user, 'zone_error'))
                return
            await show_batch(message, user)
        elif result := re.fullmatch(r'add:([0-9a-f]{16})', data):
            d = store.data['drafts'].get(str(user), {})
            if zone is None or d.get('id') != result.group(1):
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            drafts = basket(user)
            if d['id'] in drafts or len(drafts) >= MAX_BATCH:
                await cb.answer(say(user, 'batch_full'), show_alert=True)
                return
            drafts[d['id']] = snapshot(d)
            store.save()
            await cb.answer(say(user, 'added'))
            await show_batch(message, user)
        elif result := re.fullmatch(r'remove:([0-9a-f]{16})', data):
            reset(user)
            basket(user).pop(result.group(1), None)
            store.save()
            await cb.answer()
            await show_batch(message, user)
        elif result := re.fullmatch(r'pub:([0-9a-f]{16})', data):
            d = store.data['drafts'].get(str(user), {})
            if d.get('id') != result.group(1):
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            await cb.answer()
            await pick_group(message, user, dict(stage='dest', flow=secrets.token_hex(4), purpose='pub', draft_id=d['id']))
        elif data == 'plan':
            if not zone or not basket(user):
                await cb.answer(say(user, 'no_batch'), show_alert=True)
                return
            await cb.answer()
            await pick_group(message, user, dict(stage='dest', flow=secrets.token_hex(4), purpose='plan',
                                                 drafts=list(basket(user).values())))
        elif result := re.fullmatch(r'g:([0-9a-f]{8}):(-[1-9][0-9]*)', data):
            entry = flow_entry(user, result.group(1), 'dest')
            chat_id = int(result.group(2))
            group = groups.get(str(chat_id), {})
            if entry is None or not group.get('active'):
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            await cb.answer()
            entry.update(chat_id=chat_id, thread_id=None)
            if group.get('forum'):
                entry['stage'] = 'topic'
                flow = entry['flow']
                rows = [[(say(user, 'general_topic'), f't:{flow}:0')]]
                rows += [[('# ' + name, f't:{flow}:{tid}')] for tid, name in list(group.get('topics', {}).items())[:30]]
                rows.append([(say(user, 'back'), 'batch' if entry['purpose'] == 'plan' else 'draft')])
                await message.answer(say(user, 'pick_topic', title=group.get('title') or chat_id) + '\n\n'
                                     + say(user, 'topic_hint', bot=bot_username), reply_markup=keyboard(*rows))
                return
            await destination_chosen(message, user, entry, bot)
        elif result := re.fullmatch(r't:([0-9a-f]{8}):([0-9]{1,10})', data):
            entry = flow_entry(user, result.group(1), 'topic')
            thread = int(result.group(2)) or None
            if entry is None or (thread and str(thread) not in groups.get(str(entry['chat_id']), {}).get('topics', {})):
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            await cb.answer()
            entry['thread_id'] = thread
            await destination_chosen(message, user, entry, bot)
        elif result := re.fullmatch(r'(anon|panon):([0-9a-f]{16})', data):
            kind, nonce = result.groups()
            holder = confirmations.get(user) if kind == 'anon' else (planning.get(user) or {}).get('entry')
            current = (planning.get(user) or {}).get('nonce') if kind == 'panon' else (holder or {}).get('nonce')
            if not holder or current != nonce:
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            holder['anonymous'] = not holder['anonymous']
            await cb.answer()
            yes, back = ('confirm', 'draft') if kind == 'anon' else ('plan_confirm', 'batch')
            note = mode_line(user, holder['anonymous'])
            if kind == 'anon' and holder.get('resend'):
                yes = 'resend'
                note = say(user, 'resend_warn', title=label_of(user, holder['chat_id'], holder['thread_id'])) + '\n\n' + note
            elif kind == 'panon' and planning[user].get('repeat'):
                note = say(user, 'plan_repeat', n=planning[user]['repeat']) + '\n\n' + note
            with suppress(TelegramBadRequest):
                await message.edit_text(note,
                                        reply_markup=confirm_rows(user, nonce, holder['anonymous'], yes, kind, back))
        elif result := re.fullmatch(r'd:([0-9a-f]{8}):([0-9]{8})', data):
            entry = flow_entry(user, result.group(1), 'when', 'times', 'ai_time')
            if entry is None:
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            try:
                day = datetime.strptime(result.group(2), '%Y%m%d').date()
            except ValueError:
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            entry.update(stage='times', day=day, picks=[])
            if not free_slots(entry):
                await cb.answer(say(user, 'plan_error'), show_alert=True)
                entry['stage'] = 'when'
                return
            await cb.answer()
            text, markup = times_view(user, entry)
            await message.answer(text, reply_markup=markup)
        elif result := re.fullmatch(r'h:([0-9a-f]{8}):([0-9]{4})', data):
            entry = flow_entry(user, result.group(1), 'times')
            slot = f'{result.group(2)[:2]}:{result.group(2)[2:]}'
            if entry is None or slot not in SLOTS:
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            if slot in entry['picks']:
                entry['picks'].remove(slot)
            elif len(entry['picks']) >= 4:
                await cb.answer(say(user, 'times_max'), show_alert=True)
                return
            else:
                entry['picks'].append(slot)
            await cb.answer()
            text, markup = times_view(user, entry)
            with suppress(TelegramBadRequest):
                await message.edit_text(text, reply_markup=markup)
        elif result := re.fullmatch(r'hd:([0-9a-f]{8})', data):
            entry = flow_entry(user, result.group(1), 'times')
            if entry is None:
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            if not entry['picks']:
                await cb.answer(say(user, 'times_empty'), show_alert=True)
                return
            await cb.answer()
            await show_plan(message, user, entry, f'{entry["day"]:%Y-%m-%d}', sorted(entry['picks']))
        elif result := re.fullmatch(r'db:([0-9a-f]{8})', data):
            entry = flow_entry(user, result.group(1), 'when', 'times', 'ai_time', 'review')
            if entry is None:
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            planning.pop(user, None)
            entry.update(stage='when', day=None, picks=[])
            await cb.answer()
            await show_dates(message, user, entry)
        elif result := re.fullmatch(r'gt:([0-9a-f]{8})', data):
            entry = flow_entry(user, result.group(1), 'when', 'times', 'ai_time', 'review')
            if entry is None:
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            if ai.timer is None:
                await cb.answer(say(user, 'time_need_key'), show_alert=True)
                return
            planning.pop(user, None)
            entry['stage'] = 'ai_time'
            await cb.answer()
            await message.answer(say(user, 'ai_time_input'), reply_markup=keyboard(
                [(say(user, 'use_buttons'), f'db:{entry["flow"]}')], [(say(user, 'stop'), 'stop')]))
        elif result := re.fullmatch(r'settle:([0-9a-f]{16})', data):
            plan = planning.get(user)
            if not plan or plan['nonce'] != result.group(1) or monotonic() > plan['deadline']:
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            entry, times = plan['entry'], plan['times']
            chat_id, thread_id = entry['chat_id'], entry['thread_id']
            async with lock:
                if (not zone or not group_ok(store, chat_id)
                        or list(basket(user).values()) != entry['drafts'] or any(t <= clock() for t in times)):
                    await cb.answer(say(user, 'old'), show_alert=True)
                    return
                for t, d in zip(times, entry['drafts']):
                    store.data['queue'][secrets.token_hex(8)] = dict(
                        owner=user, at=t, when=display_time(t, zone), draft=d, chat_id=chat_id,
                        thread_id=thread_id, title=groups.get(str(chat_id), {}).get('title', ''),
                        anonymous=entry['anonymous'], status='queued')
                basket(user).clear()
                reset(user)
                store.save()
            await cb.answer()
            with suppress(TelegramBadRequest):
                await message.edit_reply_markup(reply_markup=None)
            await message.answer(say(user, 'plan_done', n=len(times)), reply_markup=keyboard(
                [(say(user, 'queue'), 'queue:0'), (say(user, 'back'), 'menu')]))
        elif result := re.fullmatch(r'queue:([0-9]{1,6})', data):
            await cb.answer()
            await show_queue(message, user, int(result.group(1)))
        elif result := re.fullmatch(r'(job|drop|retry):([0-9a-f]{16})', data):
            action, key = result.groups()
            item = store.data['queue'].get(key, {})
            if item.get('owner') != user:
                await cb.answer(say(user, 'old'), show_alert=True)
                return
            if action == 'drop':
                async with lock:
                    if item['status'] != 'queued':
                        await cb.answer(say(user, 'old'), show_alert=True)
                        return
                    item['status'] = 'canceled'
                    store.save()
                await cb.answer(say(user, 'queue_cancelled'))
                await show_queue(message, user)
            elif action == 'retry':
                reset(user)
                drafts, d = basket(user), item['draft']
                if not zone or item['status'] not in {'missed', 'blocked', 'rejected', 'canceled'}:
                    await cb.answer(say(user, 'old'), show_alert=True)
                    return
                if d['id'] not in drafts and len(drafts) >= MAX_BATCH:
                    await cb.answer(say(user, 'batch_full'), show_alert=True)
                    return
                drafts[d['id']] = snapshot(d)
                store.save()
                await cb.answer(say(user, 'added'))
                await show_batch(message, user)
            else:
                await cb.answer()
                rows = []
                if item['status'] == 'queued':
                    rows.append([(say(user, 'queue_cancel'), f'drop:{key}')])
                elif zone and item['status'] in {'missed', 'blocked', 'rejected', 'canceled'}:
                    rows.append([(say(user, 'queue_again'), f'retry:{key}')])
                rows.append([(say(user, 'queue'), 'queue:0')])
                label = say(user, 'plan_status', status=status_text(item['status'], lang(user)))
                await send_code(message, item['draft'])
                await message.answer(f'{item["when"]} | {item_title(user, item)}\n{label}\n\n{quiz_text(item["draft"], user)}',
                                     reply_markup=keyboard(*rows), link_preview_options={'is_disabled': True})
        elif result := re.fullmatch(r'confirm:([0-9a-f]{16})', data):
            if lock.locked():
                await cb.answer(say(user, 'busy'), show_alert=True)
                return
            async with lock:
                pending = confirmations.get(user)
                entry = store.data['drafts'].get(str(user), {})
                if (not pending or pending['nonce'] != result.group(1) or pending['draft_id'] != entry.get('id')
                        or monotonic() > pending['deadline']):
                    await cb.answer(say(user, 'old'), show_alert=True)
                    return
                confirmations.pop(user)
                chat_id, thread_id = pending['chat_id'], pending['thread_id']
                if not group_ok(store, chat_id):
                    await cb.answer(say(user, 'offline'), show_alert=True)
                    return
                if not pending['resend'] and state_conflict(user, entry, chat_id, thread_id):
                    # It got sent or scheduled meanwhile: ask again with the resend warning.
                    await cb.answer()
                    await show_publish(message, user, dict(draft_id=entry['id'], chat_id=chat_id, thread_id=thread_id))
                    return
                await cb.answer()
                with suppress(TelegramBadRequest):
                    await message.edit_reply_markup(reply_markup=None)
                history_ = store.data['post_history'].setdefault(entry['id'], {})
                key = post_key(chat_id, thread_id)
                before = (entry['posts'].get(key), history_.get(key))
                entry['posts'][key] = history_[key] = 'pending'
                store.save()
                title = label_of(user, chat_id, thread_id)
                try:
                    posted = await post_quiz(bot, entry, chat_id, thread_id, pending['anonymous'], timeout=20)
                except (TelegramBadRequest, TelegramForbiddenError):
                    for record, old in zip((entry['posts'], history_), before):
                        if old is None:
                            record.pop(key, None)
                        else:
                            record[key] = old
                    store.save()
                    await message.answer(say(user, 'rejected'))
                except (TelegramAPIError, TimeoutError, OSError):
                    await message.answer(say(user, 'uncertain'))
                else:
                    entry['posts'][key] = history_[key] = posted.message_id
                    store.save()
                    await message.answer(say(user, 'sent', title=title))
        else:
            await cb.answer(say(user, 'old'), show_alert=True)

    @dp.errors()
    async def on_error(event: ErrorEvent, bot: Bot):
        """Last safety net: tell the owner instead of failing silently."""
        update = event.update
        chat_id = None
        if update.message and update.message.chat.type == 'private':
            chat_id = update.message.chat.id
        elif update.callback_query and update.callback_query.message and update.callback_query.message.chat.type == 'private':
            chat_id = update.callback_query.message.chat.id
            with suppress(TelegramAPIError, OSError):
                await update.callback_query.answer()
        if chat_id is not None:
            reset(chat_id)
            with suppress(TelegramAPIError, OSError):
                await bot.send_message(chat_id, say(chat_id, 'unexpected'))
        return True

    dp.include_router(groups_router)
    dp.include_router(private)
    dp['background'] = background
    return dp


async def refresh_groups(bot, store):
    """At startup: refresh titles, and unlist groups the bot is no longer in."""
    for gid, entry in list(store.data['groups'].items()):
        if not entry.get('active'):
            continue
        try:
            chat = await bot.get_chat(int(gid))
        except (TelegramForbiddenError, TelegramBadRequest):
            entry['active'] = False
        except (TelegramAPIError, OSError):
            continue
        else:
            entry['title'] = plain(chat.title) or entry.get('title', '')
            entry['forum'] = bool(getattr(chat, 'is_forum', False)) or entry.get('forum', False)
    store.save()


async def run(env):
    token = env.get('BOT_TOKEN', '')
    if not token:
        raise SystemExit('Set BOT_TOKEN in the local .env file.')
    raw_ids = env.get('ADMIN_IDS', '')
    if not re.fullmatch(r'[1-9][0-9]*(?:\s*,\s*[1-9][0-9]*)*', raw_ids):
        raise SystemExit('Set ADMIN_IDS using python setup_ids.py owner first.')
    zone_key = env.get('QUIZ_TIMEZONE', '').strip() or 'Asia/Damascus'
    try:
        zone = ZoneInfo(zone_key)
    except (ZoneInfoNotFoundError, ValueError):
        raise SystemExit('QUIZ_TIMEZONE must be a valid IANA timezone, such as Asia/Damascus.') from None
    try:
        ai = make_ai(env)
    except ValueError as exc:
        raise SystemExit(f'AI settings problem ({exc}). AI_PROVIDER is ollama or gemini; model names use lowercase '
                         'letters, digits, dots and dashes; GEMINI_THINKING is minimal/low/medium/high/default.') from None
    try:
        async with Bot(token=token) as bot:
            me = await bot.get_me()
            with only_instance(BASE_DIR / 'data' / f'{me.id}.lock'):
                store = Store(BASE_DIR / 'data' / f'{me.id}.json')
                owners = {int(x) for x in raw_ids.split(',')}
                lock = asyncio.Lock()
                seed_groups(env, store)
                await refresh_groups(bot, store)
                restore(store, time())

                async def run_queue():
                    while True:
                        await send_due(bot, store, lock, owners=owners)
                        await asyncio.sleep(1)
                dp = build_dispatcher(owners, store, ai, zone, lock, bot_username=me.username or 'your_bot')
                print(f'@{me.username} is running. Press Ctrl+C to stop.', flush=True)
                worker = asyncio.create_task(run_queue())
                # handle_as_tasks stays False (ordered, simple state); slow AI calls run as background tasks instead.
                poller = asyncio.create_task(dp.start_polling(bot, close_bot_session=False, handle_as_tasks=False))
                try:
                    done, _ = await asyncio.wait({worker, poller}, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                finally:
                    for task in (worker, poller, *dp['background']):
                        if not task.done():
                            task.cancel()
                            with suppress(asyncio.CancelledError):
                                await task
                    await ai.close()
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit('The bot could not read or save local state. Check the data folder and restart.') from None
    except (TelegramAPIError, TokenValidationError):
        raise SystemExit('Telegram connection failed. Check the token and connectivity locally.') from None


if __name__ == '__main__':
    env = load_local_env()
    if env.get('MOCK_TELEGRAM', 'true').lower() != 'false':
        print('Offline mode. Set MOCK_TELEGRAM=false in .env to run the bot.')
    else:
        # Never log library traces or credential-bearing URLs.
        logging.disable(logging.CRITICAL)
        try:
            asyncio.run(run(env))
        except KeyboardInterrupt:
            pass
