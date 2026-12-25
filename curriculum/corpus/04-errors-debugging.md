---
title: 04-errors-debugging
topic: python
level: 3
license: CC0-1.0
source: NEXUS curriculum (original text)
---

# الأخطاء وتصحيحها

ثلاثة أنواع من الأخطاء: خطأ صياغة يمنع التشغيل، خطأ وقت تشغيل يوقف التنفيذ، وخطأ
منطقي يعطي نتيجة خاطئة بلا رسالة.

التقاط الخطأ المتوقع:

```python
def safe_divide(a, b):
    try:
        return a / b
    except ZeroDivisionError:
        return None
    finally:
        print("attempt done")
```

لا تلتقط `Exception` بلا سبب محدد، لأن ذلك يخفي أخطاء حقيقية. وإذا أردت رفض قيمة
غير صالحة فارفع خطأ واضحاً:

```python
def set_age(age):
    if age < 0:
        raise ValueError("age must be positive")
    return age
```

قراءة `traceback` تبدأ من الأسفل: آخر سطر يقول نوع الخطأ ورسالته، والسطر الذي قبله
يقول الملف ورقم السطر. ابدأ من هناك، لا من أعلى المخرجات.

التسجيل أفضل من الطباعة العشوائية:

```python
import logging
log = logging.getLogger("app")
log.warning("file missing: %s", path)
```

خطوات تصحيح عملية: أعد إنتاج الخطأ بأصغر مثال، اقرأ آخر سطر في traceback، افحص
المدخلات الفعلية لا المفترضة، أصلح سبباً واحداً، ثم أعد تشغيل الاختبار.

تمارين:
1. اكتب دالة تحوّل نصاً إلى عدد وترفض المدخلات غير الرقمية بخطأ مفهوم.
2. خُذ خطأً حقيقياً من مشروعك واكتب سبب حدوثه في سطر واحد قبل إصلاحه.
3. أضف تسجيلاً عند فشل قراءة ملف بدل تركه يفشل بصمت.
