# اختبارات دورة C++ | C++ Course Quiz Builder

البوت بيبدأ فاضي، بدون أسئلة جاهزة. بالخاص مع بوتك، اكتب السؤال بإيدك أو أعطه فكرة ليقترح سؤال C++ بثلاثة خيارات وجواب وشرح. راجع المسودّة وعدّلها. بعدها فيك تنشر فوراً، أو تختار مواعيد لمجموعة أسئلة. غروب الدورة مقفّل بالإعدادات من البداية.

**إذا مركّب النسخة القديمة:** وقّفها بـ `Ctrl+C`، وفك الـ ZIP الجديد بمجلد جديد. انقل أو انسخ ملف `.env` ومجلد `data/` من نسختك القديمة للمجلد الجديد، بدون رفعهم على الإنترنت. لا تستبدل `.env` بملف المثال. اعمل البيئة وثبّت المتطلبات بالمجلد الجديد متل القسم ٢ (تخطّى أمر نسخ `.env.example` إذا عندك `.env`). استعمل نفس البوت والآيديات إذا ما تغيّروا. شغّل النسخة الجديدة فقط، واترك النسخة القديمة مطفّية. اختبر أول نشر بغروب التجربة.

## الجديد بهالنسخة

### النسخة ٣
- **الكود بيطلع مرتّب:** إذا السؤال فيه كود، البوت بيبعت الكود أول شي برسالة لحاله بصندوق كود (بأسطره ومسافاته)، وبعدين التصويت كرد عليه. سؤال التصويت بيضل قصير. وقت تكتب السؤال بإيدك حط الكود تحت السؤال بأسطره، والبوت بيفصله لحاله (بيقبل كمان ```…```). Gemini صار يرجّع الكود بحقل لحاله.
- **أزرار أوضح:** «✍️ اكتب سؤال جديد بإيدك»، «📝 شوف آخر سؤال جهّزته»، «📤 ابعته هلق لغروب»، «🗂 ضيفه لقائمة الجدولة»، «🗂 قائمة الجدولة»، «🗓 شو مجدول وإيمتى»، «✅ ابعته هلق». وتحت القائمة والمسودّة وقائمة الجدولة في سطور بتشرح شو بيعمل كل زر.
- **إعادة الإرسال مسموحة:** إذا السؤال انبعت قبل لنفس الغروب، ما عاد في منع. بيطلع تنبيه «هالسؤال انبعت قبل» وزر **🔁 إعادة الإرسال**. نفس الشي بالجدولة: تنبيه وبعدين بتثبّت عادي. التعديل على سؤال انبعت صار مسموح كمان. الكبسة المكررة على نفس الزر ما بتبعت مرتين.

### النسخة ٢
- **البوت صار يشتغل بأي غروب بتضيفه عليه.** ما عاد في `TEST_GROUP_ID` و`COURSE_GROUP_ID` إجباريين. ضيف البوت لأي غروب من حسابك، وبيطلع بقائمة الغروبات تلقائياً. بالنشر أو الجدولة بتختار الغروب، وإذا الغروب فيه مواضيع (Topics) بتختار الموضوع.
- **التصويت ظاهر افتراضياً:** الأعضاء بيشوفوا مين صوّت وشو اختار. قبل التأكيد بيطلع تنبيه، وفيك تكبس «خليه مجهول».
- **الوقت بالأزرار:** كل نص ساعة من 8:00 للـ12:00 ومن 16:00 للـ22:00، من موعد لأربع مواعيد باليوم. وزر «اكتب الوقت لـ Gemini» إذا حاطط `GEMINI_API_KEY`.
- **Gemini أسرع وبيفهم السياق:** موديل Flash مع تفكير منخفض، اتصال واحد بيضل مفتوح، والبوت بيتذكّر آخر ٦ أسئلة طلعوا من الأفكار (فيك تقول «متل السابق بس أصعب»). البوت ما بيوقف وهو ناطر Gemini.
- **رسائل خطأ واضحة:** مفتاح غلط، خلص الرصيد، طلبات كتير، عطل شبكة، منطقة مو مدعومة، موديل مو موجود، وقت مو مفهوم.

## ١. اعمل البوت وجهّز الصورة

- افتح [@BotFather](https://t.me/BotFather) واضغط `/newbot`. اسم مقترح: `اختبارات دورة C++`. اختار اسم مستخدم متاح بينتهي بـ `bot`.
- من BotFather افتح `/mybots` ← اختر البوت ← **Edit Bot**. ارفع `assets/bot-avatar.png` كصورة البروفايل، وانسخ النبذة والوصف من `PROFILE.txt`. ملف معاينة القص الدائري للتأكد فقط، مو هو الصورة اللي بترفعها.
- اعمل غروب خاص للتجربة وضيف بوتك كعضو عادي، بدون صلاحيات أدمن. خلي وضع خصوصية البوت شغّال وخلي الغروب يسمح له يرسل تصويتات. ما تحتاج حساب وسيط أو كود تسجيل دخول حسابك.

## ٢. جهّز المشروع محلياً

فك الضغط وافتح الطرفية داخل المجلّد. يلزم Python 3.10 أو أحدث. على Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

على macOS / Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

بالأوامر الجاية استعمل مسار Python تبع بيئتك بدل `python` (`.\.venv\Scripts\python.exe` أو `.venv/bin/python`). افتح `.env` كنص عادي وحط التوكن بعد `BOT_TOKEN=` بدون اقتباس. لا تبعته بالدردشة ولا ترفعه على GitHub أو تحطه بصورة. إذا انكشف، بدّله من BotFather.

## ٣. آيدي المالك والغروبات

1. شغّل `python setup_ids.py owner` **قبل** تشغيل `bot.py`. افتح بوتك عالخاص، اضغط Start إذا أول مرة، وابعت أمر `/setup` مع الرمز المؤقت اللي طبعته الطرفية. انسخ `ADMIN_IDS=...` إلى `.env`.
2. الغروبات ما بدها آيديات. شغّل البوت، وبعدين ضيفه لأي غروب **من حسابك أنت** (حساب موجود بـ `ADMIN_IDS`). بيوصلك عالخاص «انضفت لغروب …» والغروب بيصير بالقائمة. إذا ضافه حدا تاني، البوت ما بيحطه بالقائمة وبيخبرك.
3. غروب كان البوت فيه من قبل هالنسخة: ابعت فيه `/register@اسم_بوتك` من حسابك. وإذا كان عندك `TEST_GROUP_ID` أو `COURSE_GROUP_ID` (مع `ALLOW_COURSE_PUBLISH=true`) بملف `.env`، البوت بيضيفهم للقائمة لحاله.
4. الغروب اللي فيه مواضيع: المواضيع اللي بتنعمل بعد ما ينضاف البوت بتنحفظ بأسمائها لحالها. لموضوع قديم، ادخل عليه وابعت `/here@اسم_بوتك` (وفيك تكتب اسم بعده).
5. لازم الغروب يسمح للأعضاء يبعتوا تصويتات. ما في داعي يكون البوت أدمن، وخلي وضع الخصوصية شغّال.

## ٤. الفحص وأول تصويت

1. جرّب `python -m unittest discover -s tests -v`. ما بده توكن ولا اتصال بتيليغرام. ترك `MOCK_TELEGRAM=true` بيمنع `bot.py` من الاتصال.
2. لما يكون الآيدي مضبوط، غيّر `MOCK_TELEGRAM=false` وشغّل `python bot.py`. خليه شغّال أثناء ما تستخدم الأزرار.
3. ابعت `/start` خاص لبوتك. اختار عربي أو English من زر اللغة. بعدين **سؤال جديد** ← ابعت السؤال ← ٣ خيارات، واحد بكل سطر ← كبّس حرف الجواب الصح ← ابعت شرح أو كبّس تخطّي.
4. من المعاينة كبّس **ابعته هلق لغروب** ← اختار الغروب (والموضوع إذا في). اقرأ تنبيه «التصويت ظاهر»، وإذا بدك كبّس **خليه مجهول**، وبعدين **ابعته هلق**. جرّب التصويت من الغروب وشوف عرض الجواب والشرح. جرّب `/start` بحساب مش موجود في `ADMIN_IDS`: لازم يطلع له زر اللغة والمطوّر فقط.

**شو بينحفظ؟** البوت بيحفظ آخر مسودّة مكتملة لكل صاحب صلاحية وخيار اللغة ونتيجة النشر محلياً بمجلد `data/`. المسودّة الناقصة ما بتنحفظ. حفظ مسودّة جديدة بيستبدل القديمة. التصويت اللي نزل بيضل بتيليغرام بعد ما تطفي الكمبيوتر، بس الأزرار ما بتشتغل لحد ما ترجع تشغّل السكربت. شغّل نسخة واحدة فقط. إذا النشر طلع غير مؤكد، شيّك الغروب بنفسك قبل ما تعيد إنشاء السؤال؛ البوت ما بيعيد إرسال هالمسودّة لهالغروب تلقائياً.

## ٥. من فكرة لسؤال، اختياري

فيك تختار مزوّد توليد واحد بـ `AI_PROVIDER` بملف `.env`: `gemini` (سحابي من Google) أو `ollama` (على جهازك). بأي مزوّد، من `/start` اضغط **سؤال من فكرة** وابعت مثلاً: «سؤال للمبتدئين عن قسمة الأعداد الصحيحة في C++». السؤال بيطلع بلغة الواجهة اللي اخترتها. **عدّل المسودّة** بيسمح لك تبدّل السؤال والخيارات والجواب والشرح. راجع الدقة قبل النشر؛ النموذج ممكن يغلط. الإدخال اليدوي بيشتغل بدون أي مزوّد.

### الخيار أ: Gemini (سحابي)

1. أنشئ مفتاح API من Google AI Studio باتّباع [دليل المفاتيح الرسمي](https://ai.google.dev/gemini-api/docs/api-key). استعمل [المناطق المدعومة](https://ai.google.dev/gemini-api/docs/available-regions) للتأكد إن الخدمة متاحة بمنطقتك.
2. بملف `.env` تبع **البوت** حط `AI_PROVIDER=gemini` و`GEMINI_API_KEY=` وبعدها المفتاح، بدون اقتباس. المفتاح بيضل بجهازك. لا تبعته بالدردشة ولا ترفعه على GitHub أو تحطه بصورة. إذا انكشف، بدّله من AI Studio.
3. اختيارياً حط `GEMINI_MODEL` لموديل نصي حديث من [قائمة النماذج الرسمية](https://ai.google.dev/gemini-api/docs/models). إذا تركته فاضي بيستخدم `gemini-3.8-flash` لتوليد الأسئلة، و`gemini-3.5-flash-lite` لفهم الوقت (`GEMINI_FAST_MODEL`). مستوى التفكير `GEMINI_THINKING=low` افتراضياً (أسرع)؛ `medium` أدق بس أبطأ. أعد تشغيل البوت.
4. اختيارياً حط `COURSE_CONTEXT=` ووصف قصير للدورة، مثلاً «طلاب مبتدئين، وصلنا للمؤشرات»، ليطلع الأسئلة على مستوى الطلاب.
5. إذا Google رفض الطلب بسبب المنطقة، لازم الاتصال يطلع من بلد مدعوم: VPN على مستوى الجهاز، أو بروكسي HTTP بـ `GEMINI_PROXY=http://...`.

**الخصوصية مع Gemini:** الرسالة للخاص مع البوت بتمر بتيليغرام كأي رسالة للبوت. التوليد بيبعث الفكرة وتعليمات الصياغة وآخر ٦ أفكار مع أسئلتها (لفهم السياق، وفيك تمسحهم بزر «موضوع جديد») و`COURSE_CONTEXT` إذا حاطه. زر «اكتب الوقت لـ Gemini» بيبعت النص اللي بتكتبه مع تاريخ ووقت هلق. ما بينبعت توكن تيليغرام أو آيديات أو أسماء الغروبات. ما تبعت كلمات سر أو توكنات ضمن الفكرة. الحصص وحدود الاستخدام مبيّنة بـ [صفحة الحدود الرسمية](https://ai.google.dev/gemini-api/docs/rate-limits) ومن AI Studio، والبوت ما بيفعّل أي فوترة. البوت بيطلب النتيجة بصيغة JSON منظّمة حسب [توثيق Structured Outputs](https://ai.google.dev/gemini-api/docs/structured-output).

### الخيار ب: Ollama (على جهازك)

1. نزّل [Ollama](https://ollama.com/download) من موقعه على نفس الكمبيوتر. قبل استخدامه، عطّل ميزات السحابة باتّباع [دليل الوضع المحلي](https://docs.ollama.com/faq): اضبط `OLLAMA_NO_CLOUD=1` ببيئة **تطبيق/خادم Ollama** أو `"disable_ollama_cloud": true` في `~/.ollama/server.json`، ثم أعد تشغيل Ollama. ما في داعي تفتح منفذ للإنترنت أو تسجّل دخول.
2. نزّل النموذج مرة واحدة بالأمر `ollama pull qwen2.5:7b` (حوالي 4.7 GB للتحميل؛ يحتاج ذاكرة إضافية ليشتغل). خلي Ollama شغّال على عنوانه المحلي الافتراضي. إذا الجهاز بطيء أو ما فيه ذاكرة كافية، الخيار اليدوي بيشتغل بدون Ollama.
3. خلي `AI_PROVIDER=ollama` وأضف `ENABLE_LOCAL_AI=true` لملف `.env` تبع **البوت** وأعد تشغيل البوت.

**الخصوصية مع Ollama:** التوليد نفسه بيشتغل على جهازك: السكربت بيبعث الفكرة وتعليمات الصياغة لخادم Ollama المحلي فقط. ما في خدمة ذكاء اصطناعي أونلاين أو مفتاح API، وما بينبعت توكن تيليغرام أو آيديات الغروبات أو سجل المحادثة للنموذج.

**بأي مزوّد:** إذا فشل التوليد، مسودّتك القديمة بتضل متل ما هي.

## ٦. جدولة سؤال واحد أو دفعة

1. التوقيت الافتراضي `Asia/Damascus`. لتغييره حط `QUIZ_TIMEZONE=` واسم منطقة IANA بملف `.env` وأعد التشغيل.
2. بعد مراجعة كل مسودّة كبّس **ضيفه لقائمة الجدولة** (لحد ١٠ أسئلة، بالترتيب). كل زر بيضيف نسخة ثابتة من السؤال.
3. من **قائمة الجدولة** كبّس **كمّل: اختار الغروب والمواعيد** ← الغروب ← الموضوع إذا في ← يوم البداية ← من موعد لأربع مواعيد باليوم من الأزرار (كل نص ساعة، 8:00–12:00 و16:00–22:00) ← **تم، شوف التوزيع**.
   - أو كبّس **اكتب الوقت لـ Gemini** واكتب مثلاً «من بكرا 8 ونص الصبح و5 المسا».
   - أو ابعت سطر متل `2030-05-10 08:30 17:00` إذا بدك وقت مو بالأزرار.
4. الأسئلة بتتوزع بالترتيب على المواعيد: مثلاً ٥ أسئلة على 8:30 و17:00 = ٢ أول يوم، ٢ تاني يوم، ١ تالت يوم.
5. راجع كل سؤال وموعده واسم الغروب، واقرأ تنبيه «التصويت ظاهر» (أو كبّس **خليه مجهول**)، وبعدين **ثبّت المواعيد**. من **شو مجدول وإيمتى** فيك تلغي أي موعد قبل وقته.

**وقت النشر:** خلي الكمبيوتر صاحي، متصل بالإنترنت، والبوت شغّال. إذا طفيت الجهاز أو البوت وفات الموعد، الموعد بيطلع «فات الموعد» بدون نشر تلقائي عند التشغيل. أثناء التشغيل، تأخّر فوق ٣٠ ثانية كمان بيُسجّل كموعد فائت. من تفاصيل الموعد الفائت فيك ترجع السؤال للدفعة وتختار موعد جديد وتأكد. إذا طلع «غير مؤكد»، شيّك الغروب بنفسك قبل ما تعيد إنشاء السؤال؛ البوت ما بيجرّب يبعته مرة ثانية تلقائياً. لا تشغّل نفس البوت من مجلدين أو جهازين بنفس الوقت.

## English quick start

1. Create your bot with BotFather, update its profile using `PROFILE.txt`, and add it as a regular member to a private test group that permits polls. Keep Telegram group privacy mode enabled.
2. Create a Python 3.10+ virtual environment, install `requirements.txt`, and copy `.env.example` to `.env`. Set the bot token only in local `.env`. **Upgrading?** Stop the old bot, unzip to a fresh folder, copy your old `.env` and `data/` there, and install requirements in a new virtual environment. Do not overwrite your existing `.env`. Run the new copy only.
3. Before running the bot, run `python setup_ids.py owner`, send the printed command in a DM to your bot, and set `ADMIN_IDS`. Groups need no IDs: start the bot and add it to any group from an owner account; it is listed automatically. For a group it was already in, send `/register@your_bot` there; for an existing forum topic, send `/here@your_bot` inside it. Old `TEST_GROUP_ID`/`COURSE_GROUP_ID` values are imported automatically.
4. Run `python -m unittest discover -s tests -v` offline. Set `MOCK_TELEGRAM=false` and run `python bot.py`. In the bot DM, use `/start` → New quiz → question → three options → correct answer → optional explanation. Choose Test group, verify the destination, then confirm. Keep the course off until ready (separate `COURSE_GROUP_ID` and `ALLOW_COURSE_PUBLISH=true`).
5. **Optional AI:** pick one provider with `AI_PROVIDER` in the bot’s local `.env`. **Gemini (cloud):** create a key in Google AI Studio using the [official API key guide](https://ai.google.dev/gemini-api/docs/api-key), check [supported regions](https://ai.google.dev/gemini-api/docs/available-regions), set `AI_PROVIDER=gemini` and `GEMINI_API_KEY` in `.env`, optionally set `GEMINI_MODEL` (default `gemini-3.8-flash`; time parsing uses `GEMINI_FAST_MODEL`, default `gemini-3.5-flash-lite`; `GEMINI_THINKING` defaults to `low`) from the [official models list](https://ai.google.dev/gemini-api/docs/models), and restart the bot. Your idea, the drafting instructions, your last six ideas with their quizzes (for context; clear with New topic) and optional `COURSE_CONTEXT` go to Google; the time button sends your typed time and the current date. The bot never sends your Telegram token or group names/IDs. Keep the key in `.env` only; never send it in chat. The bot requests structured JSON per the [structured outputs doc](https://ai.google.dev/gemini-api/docs/structured-output); [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) apply and it enables no billing. **Ollama (on-device):** install [Ollama](https://ollama.com/download), [disable its cloud features](https://docs.ollama.com/faq), and restart Ollama. Run `ollama pull qwen2.5:7b` once (about 4.7 GB). Keep `AI_PROVIDER=ollama`, set `ENABLE_LOCAL_AI=true` in `.env`, and restart. Only the idea and drafting instructions go to the Ollama server on this computer; no API key. With either provider, use Idea to quiz, then edit and check the answer before confirming publication. Manual mode works with no provider.
6. **Scheduling:** timezone defaults to `Asia/Damascus` (`QUIZ_TIMEZONE` to change). From each reviewed draft choose Add to schedule batch (up to ten), then Choose group and times: group, topic, start day, then one to four half-hour buttons (08:00–12:00, 16:00–22:00), or type the time for Gemini, or send a line like `2030-05-10 08:30 17:00`. Polls are visible (members see who voted) unless you tap Make anonymous before confirming. Times are sorted within each day; the schedule ends with the last quiz. For a one-off or irregular times, use separate batches of one. Verify the full quizzes, dates, timezone, and group, then confirm. Each job can be canceled separately from Scheduled quizzes. Scheduled text is a snapshot of the reviewed quiz.
7. The computer and bot must be awake and online when each poll is due. A job already due at restart is marked Missed and not sent. Jobs more than 30 seconds late during operation are also marked Missed. Open a missed job to consciously reschedule it; uncertain sends are not retried. Run only one copy of the bot across all folders and devices. Queue, drafts, and language are saved locally under `data/`.

## Sources

- [Developer profile](https://ahmadalhariri.dev/)
- [Official Telegram bot tutorial](https://core.telegram.org/bots/tutorial) and [bot privacy mode](https://core.telegram.org/bots/features#privacy-mode)
- Official Telegram API: [getUpdates](https://core.telegram.org/bots/api/methods/getupdates.md), [sendPoll](https://core.telegram.org/bots/api/methods/sendpoll.md), [InputPollOption](https://core.telegram.org/bots/api/types/inputpolloption.md)

- Ollama official [chat API](https://docs.ollama.com/api/chat), [structured outputs](https://docs.ollama.com/capabilities/structured-outputs), and [Qwen2.5 7B model](https://ollama.com/library/qwen2.5:7b).
- Gemini API official docs: [API keys](https://ai.google.dev/gemini-api/docs/api-key), [models](https://ai.google.dev/gemini-api/docs/models), [structured outputs](https://ai.google.dev/gemini-api/docs/structured-output), [generateContent REST reference](https://ai.google.dev/api/generate-content), [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), and [available regions](https://ai.google.dev/gemini-api/docs/available-regions).
