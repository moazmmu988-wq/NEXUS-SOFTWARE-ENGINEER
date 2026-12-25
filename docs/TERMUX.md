# أوامر التثبيت والتشغيل على Termux — أمر واحد في كل سطر

كل سطر أمر كامل مستقل، يُنسخ ويُنفَّذ وحده بلا تعديل. نفّذها بالترتيب.

## أولا: تحضير Termux

**1.** تحديث الحزم:
```
pkg update -y && pkg upgrade -y
```

**2.** تثبيت الأدوات الأساسية (بايثون مع NumPy الجاهز، pip من الحزمة، git، curl، proot-distro، tmux):
```
pkg install -y python python-numpy python-pip git curl proot-distro tmux
```

**3.** منح Termux حق الوصول إلى التخزين (ستظهر نافذة إذن، اضغط Allow):
```
termux-setup-storage
```

**4.** منع أندرويد من إيقاف العمل أثناء التشغيل الطويل:
```
termux-wake-lock
```

## ثانيا: تنزيل المشروع

مكان المشروع: **المجلد الرئيسي لـ Termux** (`~/NEXUS-SOFTWARE-ENGINEER`). لا تضعه في `/sdcard`، لأن التخزين المشترك يمنع صلاحيات التنفيذ ويعرّض ملفاتك لبقية التطبيقات.

**5.** الانتقال إلى المجلد الرئيسي:
```
cd ~
```

**6.** تنزيل المشروع:
```
git clone https://github.com/moazmmu988-wq/NEXUS-SOFTWARE-ENGINEER.git
```

**7.** الدخول إلى مجلد المشروع:
```
cd ~/NEXUS-SOFTWARE-ENGINEER
```

## ثالثا: تثبيت اعتماديات بايثون

**8.** التأكد أن pip يعمل (لا تحدّث pip أبداً على Termux، فالتحديث ممنوع ويكسر حزمة `python-pip`):
```
pip --version
```

**9.** تثبيت حزم الويب والاختبار — إصدارات بايثون خالصة بلا أي مُصرِّف:
```
pip install "pydantic<2" "fastapi<0.100" "httpx<0.28" uvicorn pytest
```

**لماذا هذه الإصدارات بالذات:** `pydantic` الإصدار 2 يحتاج `pydantic-core` وهو مكتوب بلغة Rust، وحزمه الجاهزة على PyPI لنظام لينكس العادي (manylinux) لا لأندرويد aarch64، فيحاول pip بناءه من المصدر ويفشل بلا `rust` و`binutils`. الإصدار 1 بايثون خالص ويعمل مباشرة. و`httpx<0.28` مطلوب لأن FastAPI 0.99 يعتمد واجهة اختبار تغيّرت في httpx 0.28. المجموعة أعلاه مُختبرة كاملة على هذه الآلة: 39 اختباراً تمر.

## رابعا: التهيئة الأولى

**10.** تهيئة قاعدة البيانات وتثبيت المنهج وبذرة المعجم:
```
python -m nexus.cli init
```

**11.** التأكد أن الإجابة تعمل قبل أي شيء آخر:
```
python -m nexus.cli ask "ما هي القائمة في بايثون؟"
```

## خامسا: تشغيل اللوحة

**12.** تشغيل الخادم في الخلفية بحيث يبقى بعد إغلاق الطرفية:
```
termux-wake-lock && nohup python -m nexus.cli serve > ~/.nexus/serve.log 2>&1 &
```

**13.** فتح اللوحة في المتصفح:
```
termux-open-url http://127.0.0.1:8000
```

**14.** إن أردت متابعة سجل الخادم:
```
tail -f ~/.nexus/serve.log
```

**15.** لإيقاف الخادم:
```
pkill -f "nexus.cli serve"
```

## سادسا: المختبر (اختياري، يحتاج ~400 ميجابايت)

**16.** تثبيت Debian:
```
proot-distro install debian
```

**17.** تثبيت الأدوات داخل Debian:
```
proot-distro login debian -- bash -lc "apt update && apt install -y python3 python3-pip git curl"
```

## سابعا: المعاجم (اختياري)

**18.** استيراد بذرة المعجم الصغيرة (تعمل بلا إنترنت):
```
python -m nexus.cli lexicon seed
```

**19.** تنزيل WordNet 2025 (~10.8 ميجابايت) واستيراد أول 20 ألف معنى للقياس. القياس الكامل على هذه الآلة: 107,519 مدخلاً في 33 ثانية، وقاعدة البيانات تصبح ~70 ميجابايت:
```
python -m nexus.cli lexicon import-wordnet --download --limit 20000
```

**20.** ترقية ما اجتاز قواعد المعجم إلى الطبقة المخزّنة:
```
python -m nexus.cli lexicon validate --limit 20000
```

## استكشاف الأعطال

### خطأ `pkg upgrade` مع dpkg: cannot access archive ... No such file or directory

ظهر هذا على جهازك أول مرة. حالة Termux تالفة في مجلد الحزم المؤقتة، والإصلاح:

```
mkdir -p $PREFIX/tmp && chmod 700 $PREFIX/tmp
```

```
apt clean
```

```
apt update
```

```
apt install -y --fix-broken
```

ثم أعد أمر التثبيت من جديد:

```
pkg install -y python python-numpy python-pip git curl proot-distro tmux
```

### `pip install --upgrade pip` مرفوض

رسالة Termux: `Installing pip is forbidden, this will break the python-pip package`. لا تحدّث pip. استخدم `pkg install -y python-pip` و`pkg upgrade` لتحديثه مع النظام.

### فشل تثبيت `pydantic-core` أو رسالة عن Rust

أنت تحاول تثبيت pydantic 2. استخدم الأمر المحدد في الخطوة 9 (`pydantic<2`)، أو ثبّت Rust إن أردت الإصدار 2: `pkg install -y rust binutils` ثم أعد المحاولة، وتوقّع بناءً طويلاً.

### خطأ numpy: cannot locate symbol `_ZNSt6__ndk113__hash_memoryEPKvm`

ظهر هذا على جهازك: حزمة numpy في Termux مبنية ضد إصدار libc++ مختلف عن نسخة النظام، فيفشل استيرادها. الإصلاح بالترتيب:

```
pkg upgrade -y
```

```
pkg reinstall python-numpy
```

```
python -c "import numpy; print(numpy.__version__)"
```

لو طبع رقم إصدار، فالمشكلة انتهت. لو بقي الخطأ:

- **NEXUS يعمل كاملاً بلا numpy** عدا تدريب النموذج واستدعائه: التهيئة، الأسئلة، لوحة التحكم، الاستلام من inbox، المعاجم، المختبر — كلها تعمل. جرّب `python -m nexus.cli ask "ما هي القائمة في بايثون؟"` وستجد الجواب. هذا مقصود: قاعدة معرفة ترفض الإقلاع بسبب مكتبة أرقام معطوبة تجربة أولى سيئة.
- أمر التدريب وحده سيرفض برسالة واضحة تشرح السبب والخطوة التالية، لا بـ traceback.
- **البديل المدروس:** لا يوجد مسار بديل للتدريب مكتوب بلغة بايثون خالصة داخل هذا الإصدار. كتابة Transformer بلا numpy ممكنة لكنها أبطأ بمرات كثيرة على الهاتف، ولن تكون بديلاً عملياً. الاختيار الصريح: إصلاح numpy، أو العمل بلا تدريب والاعتماد على الاسترجاع من المنهج — وهو ما يعطي الإجابات المفيدة أصلاً.
- تأكد أن `python --version` هو النسخة التي تأتي معها حزمة numpy في Termux؛ الخلط بين بايثون من `pkg` وبايثون مبني يدوياً هو السبب الثاني الشائع لهذا الخطأ.

### الخادم يعمل لكن المتصفح لا يفتح

تأكد أن العنوان `http://127.0.0.1:8000` بالضبط، وأن الخادم ما زال حياً: `tail -f ~/.nexus/serve.log`.

## ملاحظات لا بد منها

- **الخادم محلي فقط** على `127.0.0.1`، لا يُفتح على الشبكة ولا يحتاج إنترنت للعمل من المنهج.
- أندرويد قد يوقف الخادم عند إغلاق الشاشة طويلاً. `termux-wake-lock` يقلل ذلك كثيراً، لكنه ليس ضماناً. البديل: تشغيله عند الحاجة بـ `python -m nexus.cli serve` في نافذة `tmux`.
- لو ظهر `externally-managed-environment` عند pip، فأنت تستخدم بايثون النظام في توزيعة، لا Termux. في Termux لا يظهر هذا الخطأ.
- إن أردت العمل داخل جلسة tmux بدل الخلفية: `tmux new -s nexus` ثم أمر التشغيل، وللخروج من الجلسة دون إيقافه: `Ctrl+B` ثم `D`.
- **مساحة التخزين:** المنهج والبذرة لا يتجاوزان 240 كيلوبايت. قاعدة البيانات بعد استيراد WordNet كاملاً قد تصل إلى 80–150 ميجابايت. تأكد من المساحة قبل الأمر 19 بلا `--limit`.
