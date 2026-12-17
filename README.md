<div align="center">

<img src="assets/bot-avatar.png" alt="Quiz bot logo" width="160" />

# Telegram Quiz Scheduler

**Write a quiz once, post it as a native Telegram quiz poll in any group or topic, now or on a schedule.**

<p>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" />
  <img alt="aiogram 3" src="https://img.shields.io/badge/aiogram-3.31-2CA5E0?style=for-the-badge&logo=telegram&logoColor=white" />
  <img alt="Gemini" src="https://img.shields.io/badge/AI-Gemini-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white" />
  <img alt="Ollama" src="https://img.shields.io/badge/AI-Ollama-000000?style=for-the-badge&logo=ollama&logoColor=white" />
  <img alt="Arabic and English" src="https://img.shields.io/badge/UI-Arabic%20%7C%20English-F2C14E?style=for-the-badge" />
</p>

[Features](#-features) ·
[How it works](#-how-it-works) ·
[Quick start](#-quick-start) ·
[Configuration](#%EF%B8%8F-configuration) ·
[AI drafting](#-ai-drafting-optional) ·
[Scheduling](#-scheduling) ·
[العربية](#-بالعربي)

</div>

---

## ✨ Features

<table>
<tr>
<td width="50%" valign="top">

### ✍️ Draft in private
Write the question, three options, the correct answer and an optional explanation in a private chat with the bot. Review the draft and edit any part before it goes anywhere.

</td>
<td width="50%" valign="top">

### 🤖 Or let AI draft it
Send an idea in plain words and get a full draft back from **Google Gemini** (cloud) or **Ollama** (on your own computer). It remembers your last 6 generated questions, so "like the last one but harder" works.

</td>
</tr>
<tr>
<td valign="top">

### 👥 Any group, any topic
Add the bot to a group from your own account and it appears in the group list on its own. Forum groups are supported: pick the topic when you post. No group IDs to copy.

</td>
<td valign="top">

### 🗓 Batch scheduling
Queue up to **10** quizzes, pick a start day and 1 to 4 times a day, and they post in order. Use buttons, a typed line, or describe the time in your own words for Gemini.

</td>
</tr>
<tr>
<td valign="top">

### 💻 Code-friendly
If a question includes code in any language, the bot sends it first as a formatted code block, then the poll as a reply, so the poll question stays short.

</td>
<td valign="top">

### 🛡 Safe by design
Only owners in `ADMIN_IDS` can draft or post. Polls are visible by default with a clear warning and a one-tap **Make anonymous**. Missed or unconfirmed posts are never re-sent silently.

</td>
</tr>
</table>

> **Works for any subject.** Languages, math, science, history, religion or programming: write the quiz yourself, or describe the subject and level and let the AI draft it. Code questions in any programming language get their own code block.

## 🔄 How it works

```mermaid
flowchart LR
    A[💬 Private chat<br/>with the bot] --> B{New quiz}
    B -->|Write it| C[Question · 3 options<br/>answer · explanation]
    B -->|Idea → AI| D[Gemini or Ollama<br/>drafts a quiz]
    C --> E[📝 Review & edit]
    D --> E
    E -->|Send now| F[Pick group<br/>and topic]
    E -->|Add to list| G[🗂 Scheduling list<br/>up to 10]
    G --> H[Start day +<br/>1–4 times a day]
    F --> I[✅ Quiz poll<br/>in the group]
    H --> I
```

## 🚀 Quick start

**Requirements:** Python 3.10 or newer, and a bot token from [@BotFather](https://t.me/BotFather).

### 1. Create the bot

1. In [@BotFather](https://t.me/BotFather) send `/newbot` and pick a username that ends in `bot`.
2. Optional: under `/mybots` → **Edit Bot**, upload `assets/bot-avatar.png` as the profile photo. `PROFILE.txt` has sample about/description text you can adapt.
3. Keep the bot's **privacy mode on**. It only needs to be a regular member of a group that allows polls; admin rights are not needed.

### 2. Install

```bash
git clone https://github.com/0Ahmad0/telegram-quiz-scheduler.git
cd telegram-quiz-scheduler
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

<details>
<summary>Windows PowerShell</summary>

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

</details>

Open `.env` and put your token after `BOT_TOKEN=` (no quotes). In the commands below, use your environment's Python (`.venv/bin/python` or `.\.venv\Scripts\python.exe`).

> [!CAUTION]
> `.env` holds your secrets and is git-ignored. Never commit it, paste it in a chat or show it in a screenshot. If a token or key leaks, revoke it in BotFather or Google AI Studio.

### 3. Set the owner

Run this **before** starting the bot:

```bash
python setup_ids.py owner
```

It prints a one-time code. Send `/setup <code>` to your bot in a private chat, then copy the printed `ADMIN_IDS=...` line into `.env`. Several owners can be listed, separated by commas.

### 4. Test offline, then run

```bash
python -m unittest discover -s tests -v   # no token or network needed
```

When the tests pass, set `MOCK_TELEGRAM=false` in `.env` and start the bot:

```bash
python bot.py
```

Keep it running while you use the bot. Then add the bot to a group **from an owner account**: you get a private message that it joined, and the group is ready to use.

### 5. Your first quiz

`/start` in the bot's private chat → **Write a new quiz** → question → three options, one per line → tap the correct letter → explanation or **No explanation** → **Send it now to a group** → choose the group (and topic) → **Send it now**.

## ⚙️ Configuration

All settings live in the local `.env` file. Restart the bot after changing it.

| Variable | Required | Default | What it does |
|---|:---:|---|---|
| `BOT_TOKEN` | ✅ | | Token from BotFather. |
| `ADMIN_IDS` | ✅ | | Owner user IDs, comma-separated. Fill it with `setup_ids.py owner`. |
| `MOCK_TELEGRAM` | | `true` | Offline dry run. Set to `false` to actually run the bot. |
| `QUIZ_TIMEZONE` | | `Asia/Damascus` | IANA timezone used for scheduling, e.g. `Europe/Berlin`. |
| `AI_PROVIDER` | | `ollama` | `ollama` or `gemini`. |
| `ENABLE_LOCAL_AI` | | `false` | Set `true` to use Ollama for drafting. |
| `GEMINI_API_KEY` | | | Google AI Studio key. Also enables the "type the time for Gemini" button. |
| `GEMINI_MODEL` | | `gemini-3.8-flash` | Model used to draft quizzes. |
| `GEMINI_FAST_MODEL` | | `gemini-3.5-flash-lite` | Model used to read typed times. |
| `GEMINI_THINKING` | | `low` | `minimal`, `low`, `medium`, `high` or `default`. Higher is slower but more careful. |
| `GEMINI_PROXY` | | | Optional `http(s)://` proxy for Gemini requests. |
| `COURSE_CONTEXT` | | | Short note about your audience or subject (up to 500 characters) added to the AI prompt, e.g. "first-year students, biology chapter 3". |
| `STARS_PRICE` | | `100` | Price in Telegram Stars to unlock the quiz bank after the free 50 questions. |
| `PAY_CONTACT` | | developer's Telegram | `https://` link students open to ask you for manual activation. |
| `EMOJI_MAP` | | | Optional premium emoji for any ordinary emoji the bot uses, as `emoji:id` pairs separated by commas, e.g. `EMOJI_MAP=⭐:5368324170671202286,📅:5368324170671202287`. `/emoji` prints this line for you. |
| `EMOJI_<NAME>` | | | Optional premium (custom) emoji id for one button emoji, e.g. `EMOJI_BANK=5368324170671202286`. `/emoji` is easier. Names: `BANK`, `CPP`, `JAVA`, `PYTHON`, `ALGORITHMS`, `PROBLEM_SOLVING`, `NEXT`, `START`, `SECTIONS`, `RESTART`, `STAR`, `CONTACT`, `REQUEST`, `STATS`, `LOCK`, `TROPHY`, `CHECK`, `BACK`, `GIFT`, `CHART`, `USERS`, `NEW`, `FIRE`. |

<details>
<summary>Upgrading from the old fixed-group setup</summary>

Older versions used `TEST_GROUP_ID`, `COURSE_GROUP_ID` (with `ALLOW_COURSE_PUBLISH=true`) and optional `TEST_TOPIC_ID` / `COURSE_TOPIC_ID`. If they are still in `.env`, those groups are imported into the group list automatically. Keep your existing `.env` and `data/` folder when you upgrade, and run only one copy of the bot.

</details>

## 💬 Commands

| Where | Command | What it does |
|---|---|---|
| Private chat | `/start` | Opens the main menu. Non-owners only see the language and developer buttons. |
| Private chat | `/cancel` | Stops the current step. |
| Private chat | `/menu` or `/help` | Opens the main menu with the help text. Any other text with no step waiting also brings the menu back. |
| Group | `/start@your_bot` or `/menu@your_bot` | Opens the menu in the owner's private chat; nothing is posted in the group. |
| Group | `/register@your_bot` | Adds a group the bot was already in before this version. Send it from an owner account. |
| Forum topic | `/here@your_bot [name]` | Adds an existing topic to the list. Send it inside the topic. New topics are picked up on their own. |
| Private chat | `/quiz` | Opens the programming quiz bank (everyone). |
| Private chat | `/stats` | Visitor numbers (owners only). |
| Private chat | `/activate <user id>` / `/deactivate <user id>` | Unlocks or locks the quiz bank for a student (owners only). |
| Private chat | `/emoji` + premium emoji | Makes each premium emoji replace the ordinary emoji it stands for, everywhere the bot writes, at once (owners only). `/emoji https://t.me/addemoji/<pack>` takes them from a public premium emoji pack instead, matching each pack emoji to the ordinary emoji it stands for. `/emoji` alone shows which emoji are still ordinary; `/emoji reset` goes back to ordinary emoji. |
| Private chat | `/paysupport`, `/terms` | Payment help and terms, as Telegram asks of bots that sell with Stars. |

## 🤖 AI drafting (optional)

Choose one provider with `AI_PROVIDER`. Manual quizzes work with no provider at all. Always check the answer and explanation before posting; models can be wrong.

<details>
<summary><b>Gemini</b> (Google cloud)</summary>

1. Create a key in Google AI Studio using the [official API key guide](https://ai.google.dev/gemini-api/docs/api-key), and check [available regions](https://ai.google.dev/gemini-api/docs/available-regions).
2. In `.env` set `AI_PROVIDER=gemini` and `GEMINI_API_KEY=` followed by your key.
3. Optionally pick models from the [official models list](https://ai.google.dev/gemini-api/docs/models) and set `GEMINI_THINKING`.
4. If Google refuses your region, route the connection through a supported country with a system VPN or `GEMINI_PROXY`.

The bot shows a clear message for a wrong key, used-up quota, too many requests, network errors, an unsupported region or an unknown model. A failed request never touches your saved draft.

**What is sent to Google:** your idea, the drafting instructions, your last 6 ideas with their quizzes (clear them with **Forget earlier questions**) and `COURSE_CONTEXT` if set. The time button sends your typed text and the current date. Your Telegram token, group names and IDs are never sent. See [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits); the bot enables no billing.

</details>

<details>
<summary><b>Ollama</b> (on your computer)</summary>

1. Install [Ollama](https://ollama.com/download) on the same computer and [turn off its cloud features](https://docs.ollama.com/faq).
2. Pull the model once: `ollama pull qwen2.5:7b` (about 4.7 GB).
3. In `.env` keep `AI_PROVIDER=ollama`, set `ENABLE_LOCAL_AI=true`, and restart the bot.

Drafting runs on your machine against Ollama's local address. No API key and no online AI service.

</details>

## 🗓 Scheduling

1. From a reviewed draft tap **Add to the scheduling list** (up to 10 quizzes, kept in order).
2. Open **Scheduling list** → **Next: choose group and times** → group → topic → start day.
3. Pick 1 to 4 times a day from the half-hour buttons (08:00–12:00 and 16:00–22:00), or:
   - tap **Type the time for Gemini** and write something like "from tomorrow at 8:30 am and 5 pm", or
   - send a line such as `2030-05-10 08:30 17:00`.
4. Quizzes spread in order over the times: 5 quizzes at 08:30 and 17:00 means 2 on day one, 2 on day two, 1 on day three.
5. Review every quiz, time and group, then **Save these times**. Cancel any single time from **What is scheduled**.
6. When each scheduled quiz is posted (or refused, missed or blocked), the bot tells you in private, with the reason in plain words and the menu under it. After a restart it sends one summary of times missed while it was off.

Every send, now or scheduled, ends on the main menu with a one-line result. If Telegram refuses a poll the result says why: the topic was deleted or closed, the bot was removed, the group does not allow polls, or the text is too long. A deleted topic or a group that removed the bot is taken off the list, and a code message is deleted again if its poll could not be posted.

> [!IMPORTANT]
> The computer must be awake, online and running the bot when a quiz is due. A time that passed while the bot was off, or a send more than 30 seconds late, is marked **Missed** and is not posted automatically; you can put it back on the list and pick a new time. An **Unconfirmed** send is never retried, so check the group yourself first.

## 🎓 Programming quiz bank

Everyone who opens the bot in private gets **Programming quizzes** on the menu: C++, Java, Python, Algorithms & logic, and Problem solving, 150 questions each (20 easy, 30 medium, 60 hard, 40 expert).

- Each student gets their own random order. The first 50 questions of a section mix 10 easy, 20 medium, 10 hard and 10 expert; after that the levels climb from easy to expert.
- Questions come as quiz polls with 4 to 6 close options and the right answer in a different place each time. Code goes first in its own code block. Progress per section and level is saved.
- **Free limit:** 50 questions in total across all sections. Then the student can pay with **Telegram Stars** (`STARS_PRICE`, unlocked at once) or tap **Ask the developer to activate**, which sends you their id with an **Activate** button. Owners are never limited.
- **Visitors:** owners see a **Statistics** button with total users, active today and this week, and new today and this week.
- **Quiz details:** under Statistics, **Quiz details** shows for each section how many students started it, how many questions they got and how many they answered right; answers and right answers per level; the average per student; and how many reached the free limit, how many of them were activated, and how many activation requests came in.
- **Premium look:** buttons use Telegram's colored styles, and every emoji the bot writes (messages, buttons, quiz questions and options) can be premium. From the owner account (it needs Telegram Premium), send `/emoji` followed by the premium emoji you want: each one replaces the ordinary emoji it is based on, straight away and without a redeploy. Or send `/emoji` with the link of any public premium emoji pack (`https://t.me/addemoji/...`) and the bot picks, for every emoji it uses, the first pack emoji made for it. The bot first sends a test button, and saves nothing if Telegram refuses. The choice is kept in `data/`; to keep it after a data reset, put the `EMOJI_MAP` line that `/emoji` prints into your settings. If Telegram ever refuses a message with premium emoji, the bot sends it with ordinary emoji and writes Telegram's reason to the logs. Code blocks are never changed.

The questions live in `question_bank/*.json`. Every code question was run with the real compiler or interpreter and its printed output matched the right option. Read through the concept questions before going live.

> [!WARNING]
> If a group sees the bot repeat members' messages, another program is running with the same bot token. This bot never answers ordinary group messages. Revoke the token in @BotFather, put the new one in `.env`, and start only this bot. The bot also stops at start-up if the token is connected to a webhook somewhere else.

## 🔐 Privacy and data

- Drafts, the scheduling queue, the group list and language choice are stored locally in `data/` (git-ignored).
- Only one copy of the bot can run per bot account; a lock file prevents two copies sharing state.
- Posting the same quiz to the same group again is allowed, but the bot warns you first and shows **Send it again**.

## 🗂 Project structure

```text
telegram-quiz-scheduler/
├── bot.py             # Bot, menus, drafts, groups and publishing
├── quiz_ai.py         # Gemini and Ollama drafting, time parsing
├── quiz_schedule.py   # Scheduling queue and poll posting
├── quiz_bank.py       # Programming quiz bank, paywall, Stars and visitor stats
├── question_bank/     # 150 questions per section (JSON)
├── setup_ids.py       # One-time owner ID setup
├── tests/             # Offline test suite
├── assets/            # Bot avatar (general, plus a C++ variant)
├── .env.example       # Settings template
└── requirements.txt
```

---

<div dir="rtl">

## 🇸🇾 بالعربي

بوت تيليغرام بيخليك تجهّز كويزات بالخاص معه، وتنشرها كتصويت كويز أصلي بأي غروب أو موضوع، فوراً أو بمواعيد. بيشتغل لأي مادة، والواجهة عربي وإنجليزي.

### شو بيعمل

- **✍️ سؤال بإيدك:** سؤال وتلات خيارات والجواب الصح وشرح اختياري، وبتراجعه وبتعدّله قبل النشر.
- **✨ سؤال من فكرة:** بتكتب فكرة بأي مادة ومستوى، وGemini أو Ollama بيجهّز مسودّة بتراجعها، وبيتذكّر آخر ٦ أسئلة.
- **👥 أي غروب:** ضيف البوت لأي غروب من حسابك وبيطلع بالقائمة لحاله، ومع دعم المواضيع (Topics).
- **🗓 جدولة:** لحد ١٠ أسئلة، من موعد لأربع مواعيد باليوم، بالأزرار أو بسطر أو بكلامك لـ Gemini.
- **💻 الكود مرتّب:** أسئلة البرمجة بأي لغة، الكود بينبعت برسالة لحاله بصندوق كود، والتصويت تحته.
- **📋 القائمة بترجع لحالها:** بعد كل إرسال لغروب أو موضوع، أو كويز مجدول نزل، بيوصلك سطر بالنتيجة (ومع السبب إذا تيليغرام رفض) والقائمة تحته. وإذا ابعتت `/start@البوت` بالغروب بتفتحلك القائمة بالخاص.
- **🛡 أمان:** بس المالكين بـ `ADMIN_IDS` بيجهّزوا وبينشروا. التصويت ظاهر افتراضياً مع تنبيه وزر «خليه مجهول».
- **🎓 اختبارات البرمجة للكل:** C++ وJava وPython والخوارزميات والمنطق وحل المشكلات، ١٥٠ سؤال لكل قسم بترتيب عشوائي ومتدرّج. أول ٥٠ سؤال مجاناً (١٠ سهل، ٢٠ جيد، ١٠ صعب، ١٠ صعب جداً)، وبعدها الدفع بنجوم تيليغرام أو طلب تفعيل منك (`/activate`).
- **📊 عدد الزوار:** زر للمالكين فيه كل المستخدمين، واللي فاتوا اليوم وهالأسبوع، والجداد.

### التشغيل بسرعة

1. اعمل بوت من [@BotFather](https://t.me/BotFather)، وخلي وضع الخصوصية شغّال.
2. اعمل بيئة Python 3.10+ وثبّت `requirements.txt`، وانسخ `.env.example` لـ `.env` وحط التوكن بعد `BOT_TOKEN=`. لا ترفع `.env` ولا تبعته لحدا.
3. شغّل `python setup_ids.py owner` قبل البوت، وابعت للبوت بالخاص `/setup` مع الرمز، وانسخ `ADMIN_IDS=...` لـ `.env`.
4. جرّب `python -m unittest discover -s tests -v`، وبعدين حط `MOCK_TELEGRAM=false` وشغّل `python bot.py`.
5. ضيف البوت لغروب من حسابك (عضو عادي بيكفي، بس لازم الغروب يسمح بالتصويتات)، وابعت `/start` بالخاص وابدأ.

غروب كان فيه البوت من قبل: ابعت فيه `/register@اسم_بوتك`. موضوع قديم: ادخل عليه وابعت `/here@اسم_بوتك`.

**وقت النشر:** خلي الكمبيوتر صاحي ومتصل والبوت شغّال. الموعد اللي بيفوت ما بينبعت تلقائياً، وفيك ترجّعه لقائمة الجدولة وتختار موعد جديد.

</div>

---

<div align="center">

Built by **[Ahmad Alhariri](https://ahmadalhariri.dev/)**

<sub>Telegram docs: <a href="https://core.telegram.org/bots/tutorial">bot tutorial</a> · <a href="https://core.telegram.org/bots/features#privacy-mode">privacy mode</a> · <a href="https://core.telegram.org/bots/api#sendpoll">sendPoll</a></sub>

</div>
