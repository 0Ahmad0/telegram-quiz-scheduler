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
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramNotFound
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import ChatMemberUpdated, ErrorEvent, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.token import TokenValidationError

from quiz_bank import BankSettings, plain_markup, setup_bank
from quiz_ai import (HISTORY_TURNS, LIMITS, AISetup, GenerationError, clean_code, clean_options, clean_text, make_ai,
                     split_code, split_options, text_units)
from quiz_schedule import (MAX_BATCH, REFUSED, SLOTS, code_html, display_time, forget_target, group_ok, make_plan, migrate,
                           only_instance, post_link, post_quiz, reserved, restore, send_due, send_error, snapshot)

BASE_DIR = Path(__file__).resolve().parent
SITE = 'https://ahmadalhariri.dev/'
DEV_LINKS = {'github': 'https://github.com/0Ahmad0', 'linkedin': 'https://www.linkedin.com/in/ahmadhariri',
             'telegram': 'https://t.me/Ahmad_Alhariri', 'channel': 'https://t.me/Hariri_3'}
TEXT = {
    'welcome': ('بوت الكويزات', 'Quiz Bot'),
    'language': ('🌐 اللغة', '🌐 Language'),
    'developer': ('👨‍💻 المطوّر', '👨‍💻 Developer'),
    'bio': ((
        '<b>👨‍💻 أحمد الحريري</b>\n'
        'مهندس برمجيات · خبير Flutter\n'
        '<i>Build once. Scale forever.</i>\n\n'
        'أكثر من ٤ سنوات في بناء تطبيقات الموبايل والويب، وأكثر من ٢٠ مشروعاً لأكثر من ١٥ عميلاً، '
        'بينهم عملاء في السعودية والكويت. قاد فرق تطوير في مركز التدريب والتوظيف بجامعة دمشق، '
        'وعمل مطوّر تطبيقات أول لدى محافظة درعا.\n\n'
        '<b>🛠 التقنيات</b>\n'
        'Flutter · Dart · React · Next.js · TypeScript · Node.js · Python · C++ · Firebase · PostgreSQL\n\n'
        '<b>🚀 من أعماله</b>\n'
        '• <b>SandE Shop</b>: متجر إلكتروني للمنتجات الحلال في أوروبا، على Google Play وApp Store.\n'
        '• <b>Vivafone</b>: منصة eSIM لشراء باقات الإنترنت وتفعيلها في أكثر من ١٤٠ دولة.\n'
        '• <b>بوابة دوام محافظة درعا</b>: حضور إلكتروني برموز QR متجددة، يكمل المزامنة تلقائياً بعد انقطاع الإنترنت.\n'
        '• <b>بوت وِرد</b>: يرسل وردك اليومي من القرآن على تيليغرام ويتابع تقدّمك حتى الختمة.\n\n'
        'عندك فكرة تطبيق أو موقع؟ تواصل معه مباشرة 👇'
    ), (
        '<b>👨‍💻 Ahmad Alhariri</b>\n'
        'Software Engineer · Flutter Expert\n'
        '<i>Build once. Scale forever.</i>\n\n'
        '4+ years building mobile and web apps, with 20+ projects for 15+ clients, '
        'including clients in Saudi Arabia and Kuwait. He led development teams at the Damascus University Training and Employment Center '
        'and worked as Senior Mobile Application Developer for Daraa Governorate.\n\n'
        '<b>🛠 Stack</b>\n'
        'Flutter · Dart · React · Next.js · TypeScript · Node.js · Python · C++ · Firebase · PostgreSQL\n\n'
        '<b>🚀 Selected work</b>\n'
        '• <b>SandE Shop</b>: halal e-commerce for Europe, live on Google Play and the App Store.\n'
        '• <b>Vivafone</b>: eSIM platform to buy and activate data plans in 140+ countries.\n'
        '• <b>Daraa Governorate Attendance Portal</b>: QR attendance with rotating codes that syncs on its own after an outage.\n'
        '• <b>Ward Bot</b>: a Telegram bot that delivers your daily Quran portion and tracks progress to a full Khatma.\n\n'
        'Have an app or website in mind? Reach him directly 👇'
    )),
    'site': ('🌐 الموقع والأعمال', '🌐 Website & portfolio'),
    'dev_tg': ('💬 راسله على تيليغرام', '💬 Message on Telegram'),
    'dev_channel': ('📢 قناته', '📢 Channel'),
    'student': ('🧠 جرّب «اختبارات البرمجة»: C++ وJava وPython والخوارزميات وحل المشكلات، كل قسم 150 سؤال من السهل للصعب جداً، وتقدّمك محفوظ.\n\nوفيك تغيّر اللغة أو تشوف معلومات المطوّر.', '🧠 Try the programming quizzes: C++, Java, Python, algorithms and problem solving, 150 questions each from easy to expert, with your progress saved.\n\nYou can also switch language or view developer info.'),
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
    'rejected': ('❌ ما نزل الكويز بـ {title}.', '❌ The quiz was not posted to {title}.'),
    'uncertain': ('⚠️ ما قدرت أتأكد إذا نزل الكويز بـ {title} (الاتصال انقطع أو طوّل). شيّك الغروب؛ إذا ما نزل، ابعته مرة تانية من «شوف آخر سؤال جهّزته».', '⚠️ Could not confirm the post to {title} (connection dropped or timed out). Check the group; if it is not there, send it again from your draft.'),
    'why_topic_gone': ('السبب: الموضوع انحذف من الغروب، فشلته من القائمة.', 'Reason: the topic was deleted, so it was removed from the list.'),
    'why_topic_closed': ('السبب: الموضوع مسكّر. افتحه بالغروب وجرّب مرة تانية.', 'Reason: the topic is closed. Reopen it and try again.'),
    'why_kicked': ('السبب: البوت مو بالغروب هلق (انطرد أو الغروب انحذف). ضيفه من جديد وبيرجع للقائمة.', 'Reason: the bot is no longer in the group. Add it again and it comes back to the list.'),
    'why_no_polls': ('السبب: الغروب ما بيسمح للبوت يبعت تصويتات. فعّل «إرسال التصويتات» بصلاحيات الأعضاء، أو خلّي البوت مشرف.', 'Reason: the group does not let the bot send polls. Allow polls for members or make the bot an admin.'),
    'why_no_rights': ('السبب: البوت ما عنده صلاحية يكتب بالغروب أو بهالموضوع.', 'Reason: the bot cannot write in this group or topic.'),
    'why_too_long': ('السبب: تيليغرام رفض النص لأنه أطول أو مو مقبول. عدّل السؤال وقصّره.', 'Reason: Telegram refused the text as too long or invalid. Edit and shorten the quiz.'),
    'why_flood': ('السبب: تيليغرام طلب نستنى قبل الإرسال. جرّب بعد دقيقة.', 'Reason: Telegram asked to wait before sending. Try again in a minute.'),
    'why_other': ('السبب ما وضح. شيّك إن البوت بالغروب وإنه مسموح إرسال التصويتات.', 'Reason unclear. Check the bot is in the group and polls are allowed.'),
    'see_post': ('👀 شوف الكويز بالغروب', '👀 Open the quiz in the group'),
    'sched_sent': ('✅ نزل الكويز المجدول ({when}) بـ {title}.', '✅ Scheduled quiz ({when}) posted to {title}.'),
    'sched_rejected': ('❌ الكويز المجدول ({when}) ما نزل بـ {title}.', '❌ Scheduled quiz ({when}) was not posted to {title}.'),
    'sched_uncertain': ('⚠️ الكويز المجدول ({when}) بـ {title} ما تأكّد نزوله. شيّك الغروب.', '⚠️ Scheduled quiz ({when}) to {title} is unconfirmed. Check the group.'),
    'sched_missed': ('⏰ فات موعد الكويز ({when}) بـ {title} وما انبعت. فيك ترجّعه للجدولة من «شو مجدول وإيمتى».', '⏰ The quiz time ({when}) for {title} passed without sending. You can reschedule it from What is scheduled.'),
    'sched_blocked': ('⛔ ما انبعت الكويز ({when}) لأن البوت مو بغروب {title} أو الغروب انشال من القائمة.', '⛔ The quiz ({when}) was not sent: the bot is not in {title} or the group was unlisted.'),
    'restart_missed': ('⏰ البوت كان طافي، وفات موعد {n} كويزات وما انبعتوا. شوفهم بـ «شو مجدول وإيمتى» وفيك ترجّعهم للجدولة.', '⏰ The bot was off and {n} quiz time(s) passed unsent. See What is scheduled to reschedule them.'),
    'restart_uncertain': ('⚠️ {n} كويزات كانوا عم ينبعتوا لما طفي البوت. شيّك الغروب إذا نزلوا.', '⚠️ {n} quiz(zes) were being sent when the bot stopped. Check the group.'),
    'menu_hint': ('اختار من القائمة 👇', 'Choose from the menu 👇'),
    'need_text': ('هالخطوة بدها رسالة نصية.', 'This step needs a text message.'),
    'use_buttons_hint': ('كمّل بالأزرار اللي بالرسالة الأخيرة، أو كبّس «وقّف وارجع».', 'Continue with the buttons in the last message, or tap Stop and go back.'),
    'still_working': ('لسا عم جهّز، استنى لحظة.', 'Still working on it, one moment.'),
    'err_question_long': ('السؤال طويل: {n} حرف والحد ٣٠٠. قصّره، وإذا فيه كود حطه تحت السؤال بأسطر لحاله.', 'The question is {n} characters; the limit is 300. Shorten it, and put any code on its own lines under it.'),
    'err_code_long': ('الكود طويل: {n} حرف والحد ١٥٠٠.', 'The code is {n} characters; the limit is 1500.'),
    'err_options_count': ('وصلني {n} خيارات. لازم ٣ بالضبط، كل خيار بسطر لحاله.', 'I got {n} options. Send exactly 3, one per line.'),
    'err_option_long': ('الخيار {i} طويل: {n} حرف والحد ١٠٠.', 'Option {i} is {n} characters; the limit is 100.'),
    'err_options_same': ('في خيارين متطابقين. لازم الثلاثة يكونوا مختلفين.', 'Two options are the same. All three must differ.'),
    'err_explanation': ('الشرح لحد ٢٠٠ حرف وبحد أقصى نزولين للسطر. اللي وصلني {n} حرف و{lines} نزلات.', 'The explanation allows 200 characters and two line breaks; this one has {n} characters and {lines} breaks.'),
    'err_idea_long': ('الفكرة طويلة: {n} حرف والحد ٦٠٠.', 'The idea is {n} characters; the limit is 600.'),
    'err_hidden': ('بالنص رموز مخفية ما بيقبلها تيليغرام. انسخه كنص عادي وابعته.', 'The text has hidden control characters. Paste it as plain text.'),
    'topic': ('التوبيك', 'Topic'),
    'busy': ('في نشر شغّال. استنى شوي.', 'A publish is in progress. Wait a moment.'),
    'publish': ('📤 ابعته هلق لغروب', '📤 Send it now to a group'),
    'plan_pick': ('📅 كمّل: اختار الغروب والمواعيد', '📅 Next: choose group and times'),
    'pick_group': ('لوين بدك تبعت؟ هي الغروبات اللي البوت موجود فيها:', 'Where to? These are the groups the bot is in:'),
    'no_groups': ('البوت مو موجود بأي غروب لسا. ضيفه لغروب من حسابك (عضو عادي بيكفي، بس لازم الغروب يسمح بالتصويتات) وبيطلع هون تلقائياً. إذا كان مضاف من قبل، ابعت بالغروب /register@{bot}', 'The bot is not in any group yet. Add it to a group from your account (a regular member is enough, but the group must allow polls) and it shows up here. If it was added earlier, send /register@{bot} in that group.'),
    'pick_topic': ('غروب «{title}» فيه مواضيع. اختار الموضوع:', '«{title}» has topics. Choose one:'),
    'general_topic': ('💬 العام (General)', '💬 General'),
    'topic_hint': ('ما لقيت الموضوع أو طالع برقم؟ ادخل عليه بالغروب وابعت /here@{bot} وبيطلع هون باسمه. لتسمّيه بإيدك: /here@{bot} الاسم',
                   'Topic missing or shown as a number? Open it in the group and send /here@{bot}; it shows up by name. To name it yourself: /here@{bot} name'),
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


def topic_name(message):
    """Telegram has no "list topics" call. Inside a topic, a message that is not an explicit reply
    carries the topic's creation message as reply_to_message, which holds the topic's name."""
    created = getattr(getattr(message, 'reply_to_message', None), 'forum_topic_created', None)
    return plain(getattr(created, 'name', None), 48)


def is_placeholder(name, thread_id):
    """Topics listed before their name was known are stored as '#<id>'."""
    return not name or name == f'#{thread_id}'


def topic_label(name, thread_id):
    return f'# {thread_id}' if is_placeholder(name, thread_id) else f'# {name}'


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


def button(label, data):
    if data.startswith('https://'):
        return InlineKeyboardButton(text=label, url=data)
    return InlineKeyboardButton(text=label, callback_data=data)


def keyboard(*rows):
    """Rows of (label, data) pairs; a ready InlineKeyboardButton (styled, premium icon) passes through as is."""
    return InlineKeyboardMarkup(inline_keyboard=[[x if isinstance(x, InlineKeyboardButton) else button(*x) for x in row]
                                                 for row in rows if row])


TG_LIMIT = 4000  # Telegram allows 4096 per message; keep a margin


def chunks(text, limit=TG_LIMIT):
    """Split a long message at paragraph, then line, boundaries so Telegram never refuses it."""
    out, current = [], ''
    for para in text.split('\n\n'):
        piece = para if not current else current + '\n\n' + para
        if text_units(piece) <= limit:
            current = piece
            continue
        if current:
            out.append(current)
        current = ''
        while text_units(para) > limit:
            cut = para[:limit]
            at = cut.rfind('\n')
            at = at if at > limit // 2 else len(cut)
            while text_units(para[:at]) > limit:
                at -= 1
            out.append(para[:at])
            para = para[at:].lstrip('\n')
        current = para
    if current or not out:
        out.append(current)
    return out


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


def build_dispatcher(owner_ids, store, ai=None, zone=None, lock=None, clock=time, bot_username='your_bot',
                     bank_settings=None, bank=None):
    ai = ai or AISetup()
    dp = Dispatcher()
    # Programming quiz bank (open to everyone), visitor count and paid unlock live in quiz_bank.py.
    bank_router = setup_bank(dp, store, owner_ids, bank_settings, clock, zone, bank)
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

    async def send_long(message, text, **kwargs):
        """Like message.answer, but long text goes in several messages; buttons stay on the last."""
        markup = kwargs.pop('reply_markup', None)
        parts = chunks(text)
        for i, part in enumerate(parts):
            await message.answer(part, reply_markup=markup if i == len(parts) - 1 else None,
                                 link_preview_options={'is_disabled': True}, **kwargs)

    def reason_line(user, reason):
        return say(user, f'why_{reason}' if f'why_{reason}' in TEXT else 'why_other')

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
                await tell(sender, owner, say(owner, key, **args))

    async def report(sender, item):
        """Tell the owner how a scheduled job ended, with the menu under it."""
        user = item['owner']
        title = item_title(user, item)
        note = say(user, f'sched_{item["status"]}', when=item.get('when', ''), title=title)
        top = ()
        if item['status'] == 'rejected':
            note += '\n' + reason_line(user, item.get('reason', 'other'))
        elif item['status'] == 'sent':
            link = post_link(item['chat_id'], item.get('message_id'), item.get('thread_id'))
            top = ((say(user, 'see_post'), link),) if link else ()
        with suppress(TelegramAPIError, OSError):
            await tell(sender, user, note, top)

    async def startup_report(sender, items):
        """After a restart: one summary per owner for jobs missed or cut off while the bot was off."""
        for owner in owner_ids:
            mine = [x for x in items if x.get('owner') == owner]
            lines = []
            missed = sum(x['status'] == 'missed' for x in mine)
            unsure = sum(x['status'] == 'uncertain' for x in mine)
            if missed:
                lines.append(say(owner, 'restart_missed', n=missed))
            if unsure:
                lines.append(say(owner, 'restart_uncertain', n=unsure))
            if lines:
                with suppress(TelegramAPIError, OSError):
                    await tell(sender, owner, '\n\n'.join(lines))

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
            await tell(bot, user, say(user, 'group_registered', title=entry['title'] or str(message.chat.id)))

    @groups_router.message(Command('start', 'menu'))
    async def group_menu(message, bot: Bot):
        """/start@bot or /menu@bot in a group: the menu opens in the owner's private chat, the group stays clean."""
        user = message.from_user.id if message.from_user else None
        if user not in owner_ids:
            return
        with suppress(TelegramAPIError, OSError):
            await tell(bot, user)

    @groups_router.message(Command('here'))
    async def here_cmd(message, bot: Bot, command: CommandObject):
        user = message.from_user.id if message.from_user else None
        if user not in owner_ids:
            return
        thread = message.message_thread_id if message.is_topic_message else None
        if not thread:
            with suppress(TelegramAPIError, OSError):
                await tell(bot, user, say(user, 'topic_outside'))
            return
        entry = register(message.chat)
        known = entry['topics'].get(str(thread))
        name = (plain(command.args, 48) or topic_name(message)
                or (None if is_placeholder(known, thread) else known) or f'#{thread}')
        entry['topics'][str(thread)] = name
        entry['forum'] = True
        store.save()
        with suppress(TelegramAPIError, OSError):
            await tell(bot, user, say(user, 'topic_registered', name=name, title=entry['title'] or str(message.chat.id)))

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

    @groups_router.message.outer_middleware()
    async def learn_topic_names(handler, message, data):
        """Any message seen in a listed topic whose name is still a number fills the name in.
        Passive: it never answers, and the message still reaches its handler."""
        with suppress(Exception):
            thread = message.message_thread_id if message.is_topic_message else None
            entry = groups.get(str(message.chat.id))
            if thread and entry and str(thread) in entry.get('topics', {}) \
                    and is_placeholder(entry['topics'][str(thread)], thread):
                name = topic_name(message)
                if name:
                    entry['topics'][str(thread)] = name
                    store.save()
        return await handler(message, data)

    @groups_router.message(F.migrate_to_chat_id)
    async def migrated(message):
        if str(message.chat.id) in groups:
            migrate(store, message.chat.id, message.migrate_to_chat_id)
            store.save()

    # ---------- private side ----------

    def menu_view(user, note='', top=()):
        """Main menu. With a note (a result or a hint) the note goes first and the help text is left out."""
        rows = [list(top)] if top else []
        rows += bank_router.menu_rows(user)
        if user in owner_ids:
            rows.append([(say(user, 'new'), 'new')])
            if ai.drafter is not None:
                rows.append([(say(user, 'idea'), 'idea')])
            rows.append([(say(user, 'draft'), 'draft')])
            if zone is not None or store.data['queue']:
                rows += [[(say(user, 'batch'), 'batch')], [(say(user, 'queue'), 'queue:0')]]
        rows.append([(say(user, 'language'), 'language'), (say(user, 'developer'), 'developer')])
        if note:
            text = note + '\n\n📋 ' + say(user, 'welcome')
        else:
            text = say(user, 'welcome') + '\n\n' + say(user, 'menu_help' if user in owner_ids else 'student')
        return text, keyboard(*rows)

    async def menu(message, user, note='', top=()):
        await tell(message.bot, user, note, top)

    async def tell(sender, user, note='', top=()):
        """The menu, sent to the user's private chat. Premium icons fall back to ordinary emoji if refused."""
        text, markup = menu_view(user, note, top)
        try:
            await sender.send_message(user, text, reply_markup=markup, link_preview_options={'is_disabled': True})
        except TelegramBadRequest:
            if not bank_router.settings.emoji:
                raise
            await sender.send_message(user, text, reply_markup=plain_markup(markup, bank_router.settings),
                                      link_preview_options={'is_disabled': True})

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
        await send_long(message, text, reply_markup=keyboard(*rows))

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
        await send_long(message, text, reply_markup=keyboard(*rows))

    async def show_queue(message, user, page=0):
        items = sorted(((key, item) for key, item in store.data['queue'].items() if item['owner'] == user),
                       key=lambda x: x[1]['at'], reverse=True)
        if not items:
            await message.answer(say(user, 'no_queue'), reply_markup=keyboard([(say(user, 'back'), 'menu')]))
            return
        page = min(page, (len(items) - 1) // 5)
        rows, lines = [], []
        for i, (key, item) in enumerate(items[page * 5:page * 5 + 5], page * 5 + 1):
            status = say(user, "plan_status", status=status_text(item["status"], lang(user)))
            if item['status'] == 'rejected' and item.get('reason'):
                status += '\n' + reason_line(user, item['reason'])
            lines.append(f'{i}. {item["when"]} | {item_title(user, item)}\n{item["draft"]["question"]}\n{status}')
            rows.append([(f'#{i}', f'job:{key}')])
        nav = []
        if page:
            nav.append((say(user, 'prev_page'), f'queue:{page-1}'))
        if (page + 1) * 5 < len(items):
            nav.append((say(user, 'next_page'), f'queue:{page+1}'))
        rows += [nav, [(say(user, 'back'), 'menu')]]
        await send_long(message, '\n\n'.join(lines), reply_markup=keyboard(*rows))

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
        except (TelegramForbiddenError, TelegramBadRequest, TelegramNotFound):
            if str(chat_id) in groups:
                groups[str(chat_id)]['active'] = False
                store.save()
            reset(user)
            await menu(message, user, say(user, 'offline'))
            return False
        except (ValueError, TelegramAPIError, OSError):
            reset(user)
            await menu(message, user, say(user, 'offline'))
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
            reset(user)
            await menu(message, user, say(user, 'old'))
            return
        again = state_conflict(user, draft, chat_id, thread_id)
        author.pop(user, None)
        nonce = secrets.token_hex(8)
        title = label_of(user, chat_id, thread_id)
        confirmations[user] = dict(nonce=nonce, draft_id=draft['id'], chat_id=chat_id, thread_id=thread_id,
                                   anonymous=False, resend=again, deadline=monotonic() + 180)
        await send_code(message, draft)
        await send_long(message, say(user, 'check', title=title) + '\n\n' + quiz_text(draft, user))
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
        # Up to 10 quizzes with code can pass Telegram's 4096 limit: pack them into safe messages.
        await send_long(message, '\n\n'.join(lines))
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
                await message.answer(say(user, 'unexpected'), reply_markup=keyboard(
                    [(say(user, 'new'), 'new'), (say(user, 'stop'), 'stop')]))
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
        reset(user)
        await menu(message, user, say(user, 'stopped') if user in owner_ids else '')

    @private.message(Command('menu', 'help'))
    async def menu_cmd(message):
        user = message.from_user.id
        reset(user)
        await menu(message, user)

    def typed_code(message):
        """Code the owner marked as code/pre in Telegram arrives as entities: take it exactly from there."""
        raw = message.text or ''
        blocks = [e for e in message.entities or () if e.type == 'pre' or (e.type == 'code' and '\n' in e.extract_from(raw))]
        if not blocks:
            return None
        units = raw.encode('utf-16-le')
        code, rest, at = [], [], 0
        for e in sorted(blocks, key=lambda e: e.offset):
            rest.append(units[at * 2:e.offset * 2].decode('utf-16-le'))
            code.append(e.extract_from(raw))
            at = e.offset + e.length
        rest.append(units[at * 2:].decode('utf-16-le'))
        return '\n'.join(x.strip() for x in rest if x.strip()), '\n'.join(code)

    def input_problem(user, stage, text, code=''):
        """Plain-words reason a typed step was refused, instead of silently asking again."""
        if re.search(r'[\x00-\x08\x0b-\x1f\x7f-\x9f]', text + code):
            return say(user, 'err_hidden')
        if stage == 'question':
            if text_units(text) > LIMITS['question']:
                return say(user, 'err_question_long', n=text_units(text))
            if text_units(code) > LIMITS['code']:
                return say(user, 'err_code_long', n=text_units(code))
        elif stage == 'options':
            options = split_options(text)
            if len(options) != 3:
                return say(user, 'err_options_count', n=len(options))
            for i, option in enumerate(options, 1):
                if text_units(option) > LIMITS['option']:
                    return say(user, 'err_option_long', i=i, n=text_units(option))
            return say(user, 'err_options_same')
        elif stage == 'explanation':
            return say(user, 'err_explanation', n=text_units(text), lines=text.count('\n'))
        return None

    LETTERS = {'a': 0, 'b': 1, 'c': 2, '1': 0, '2': 1, '3': 2, 'أ': 0, 'ا': 0, 'ب': 1, 'ج': 2}

    @private.message(F.text)
    async def input_text(message):
        user = message.from_user.id
        text = message.text.strip()
        if user not in owner_ids:
            await menu(message, user)  # students: the menu instead of silence
            return
        if text.startswith('/') or user not in author:
            # Unknown command, or text with no step waiting for it: show the menu rather than nothing.
            reset(user)
            await menu(message, user, say(user, 'menu_hint'))
            return
        entry = author[user]
        stage = entry['stage']
        if stage == 'idea':
            try:
                text = clean_text(text, 600)
            except ValueError:
                note = say(user, 'err_idea_long', n=text_units(text)) if text_units(text) > 600 else say(user, 'err_hidden')
                await message.answer(note, reply_markup=stop_key(user))
                return
            entry['stage'] = 'generating'
            await message.answer(say(user, 'idea_wait_gemini' if ai.provider == 'gemini' else 'idea_wait'))
            spawn(run_idea(message, user, entry, text))
        elif stage == 'ai_time':
            try:
                text = clean_text(text, 300, 2)
            except ValueError:
                await message.answer(say(user, 'time_unclear'), reply_markup=keyboard(
                    [(say(user, 'use_buttons'), f'db:{entry["flow"]}')], [(say(user, 'stop'), 'stop')]))
                return
            entry['stage'] = 'timing'
            await message.answer(say(user, 'ai_time_wait'))
            spawn(run_time(message, user, entry, text))
        elif stage in ('generating', 'timing'):
            await message.answer(say(user, 'still_working'))
        elif stage in ('when', 'times'):
            parts = text.split()
            if not 2 <= len(parts) <= 5:
                await message.answer(say(user, 'plan_error'), reply_markup=stop_key(user))
                return
            await show_plan(message, user, entry, parts[0], parts[1:])
        elif stage == 'correct':
            chosen = LETTERS.get(text.strip(' )().:-').lower()) if len(text) <= 3 else None
            if chosen is None:
                await prompt_step(message, user, entry)
                return
            entry.update(correct=chosen, stage='explanation')
            await prompt_step(message, user, entry)
        elif stage in ('question', 'options', 'explanation'):
            problem = None
            try:
                if stage == 'question':
                    marked = typed_code(message)
                    question, code = marked if marked is not None else split_code(text)
                    problem = input_problem(user, stage, question, code)
                    entry.update(question=clean_text(question or say(user, 'code_question'), LIMITS['question']),
                                 code=clean_code(code), stage='options')
                elif stage == 'options':
                    problem = input_problem(user, stage, text)
                    entry.update(options=clean_options(split_options(text)), stage='correct')
                else:
                    problem = input_problem(user, stage, text)
                    await finish(message, user, clean_text(text, LIMITS['explanation'], 2))
                    return
            except ValueError:
                await message.answer(problem or say(user, 'need_text'))
            await prompt_step(message, user, entry)
        else:  # waiting on a button: group, topic, or plan review
            await message.answer(say(user, 'use_buttons_hint'), reply_markup=stop_key(user))

    @private.message()
    async def other_message(message):
        """Photos, stickers, voice…: say what is expected instead of staying silent."""
        user = message.from_user.id
        entry = author.get(user)
        if user in owner_ids and entry and entry.get('stage') in ('question', 'options', 'explanation', 'idea', 'ai_time'):
            await message.answer(say(user, 'need_text'), reply_markup=stop_key(user))
            return
        reset(user)
        await menu(message, user, say(user, 'menu_hint') if user in owner_ids else '')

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
            await message.answer(say(user, 'bio'), parse_mode='HTML', link_preview_options={'is_disabled': True},
                                 reply_markup=keyboard([(say(user, 'site'), SITE)],
                                                       [('GitHub', DEV_LINKS['github']), ('LinkedIn', DEV_LINKS['linkedin'])],
                                                       [(say(user, 'dev_tg'), DEV_LINKS['telegram']),
                                                        (say(user, 'dev_channel'), DEV_LINKS['channel'])],
                                                       [(say(user, 'back'), 'menu')]))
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
            await menu(message, user, say(user, 'stopped'))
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
                await menu(message, user, say(user, 'zone_error'))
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
                rows += [[(topic_label(name, tid), f't:{flow}:{tid}')] for tid, name in list(group.get('topics', {}).items())[:30]]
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
            await menu(message, user, say(user, 'plan_done', n=len(times)))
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
                title = label_of(user, chat_id, thread_id)
                if not group_ok(store, chat_id):
                    await cb.answer()
                    reset(user)
                    await menu(message, user, say(user, 'offline'))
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
                top = ()
                try:
                    posted = await post_quiz(bot, entry, chat_id, thread_id, pending['anonymous'], timeout=20)
                except REFUSED as exc:
                    for record, old in zip((entry['posts'], history_), before):
                        if old is None:
                            record.pop(key, None)
                        else:
                            record[key] = old
                    reason = send_error(exc)
                    forget_target(store, chat_id, thread_id, reason)
                    store.save()
                    note = say(user, 'rejected', title=title) + '\n' + reason_line(user, reason)
                except (TelegramAPIError, TimeoutError, OSError):
                    note = say(user, 'uncertain', title=title)
                else:
                    if posted.chat.id != chat_id:  # the group became a supergroup on the way
                        migrate(store, chat_id, posted.chat.id)
                        key = post_key(posted.chat.id, thread_id)
                    entry['posts'][key] = history_[key] = posted.message_id
                    store.save()
                    note = say(user, 'sent', title=title)
                    link = post_link(posted.chat.id, posted.message_id, thread_id)
                    top = ((say(user, 'see_post'), link),) if link else ()
            # Every send ends on the menu with a clear result line, so the next step is one tap away.
            reset(user)
            await menu(message, user, note, top)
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
                await tell(bot, chat_id, say(chat_id, 'unexpected'))
        return True

    dp.include_router(groups_router)
    dp.include_router(bank_router)
    dp.include_router(private)
    dp['background'] = background
    dp['report'] = report
    dp['startup_report'] = startup_report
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


async def webhook_elsewhere(bot):
    """Host of a webhook set on this token by some other program, or None. Polling cannot run beside it, and
    two programs on one token both receive group messages, which is how a stray copy ends up repeating them."""
    info = await bot.get_webhook_info()
    if not info.url:
        return None
    return re.sub(r'^https?://([^/:?#]+).*$', r'\1', info.url)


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
        bank_settings = BankSettings.from_env(env, DEV_LINKS['telegram'])
    except ValueError as exc:
        raise SystemExit(f'Quiz bank settings problem: {exc}.') from None
    try:
        async with Bot(token=token) as bot:
            me = await bot.get_me()
            other = await webhook_elsewhere(bot)
            if other:
                raise SystemExit(f'This bot token is also connected to another program (a webhook at {other}). '
                                 'That program receives the same messages and may answer in groups. Remove it, or '
                                 'revoke the token in @BotFather and put the new one in .env, then start again.')
            with only_instance(BASE_DIR / 'data' / f'{me.id}.lock'):
                store = Store(BASE_DIR / 'data' / f'{me.id}.json')
                owners = {int(x) for x in raw_ids.split(',')}
                lock = asyncio.Lock()
                seed_groups(env, store)
                await refresh_groups(bot, store)
                changed = restore(store, time())
                dp = build_dispatcher(owners, store, ai, zone, lock, bot_username=me.username or 'your_bot',
                                      bank_settings=bank_settings)
                await dp['startup_report'](bot, changed)

                async def run_queue():
                    while True:
                        await send_due(bot, store, lock, owners=owners,
                                       report=lambda item: dp['report'](bot, item))
                        await asyncio.sleep(1)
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
