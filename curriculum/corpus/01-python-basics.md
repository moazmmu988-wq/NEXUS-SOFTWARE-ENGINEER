---
title: 01-python-basics
topic: python
level: 1
license: CC0-1.0
source: NEXUS curriculum (original text)
---

# أساسيات بايثون

بايثون لغة تُقرأ كالإنجليزية تقريباً: كل سطر أمر، والمسافات البادئة تحدد الكتل.
المتغير اسم يشير إلى قيمة. النوع يحدد ما يمكن عمله بالقيمة: `int` عدد صحيح،
`float` عدد بفاصلة، `str` نص، `bool` صحيح أو خاطئ.

```python
name = "NEXUS"
count = 3
ratio = 0.75
ready = count > 2

print(name, count, ratio, ready)
print(type(count), type(name))
```

الشرط ينفّذ كتلة عند تحققه فقط، والحلقة تكرر على عناصر:

```python
for step in range(3):
    print("step", step)

value = 3
while value > 0:
    print("value", value)
    value = value - 1
```

ملاحظات مهمة للمبتدئ:
- المسافة البادئة أربع مسافات، وخلط المسافات والتابات يسبب `IndentationError`.
- القسمة `/` تُرجع `float` دائماً، و`//` تُرجع الجزء الصحيح.
- `input()` تُرجع نصاً دائماً، فحوّله بـ `int()` قبل الحساب.
- القيم الفارغة و`0` و`None` تُعدّ خاطئة في الشرط.

تمارين:
1. اطبع جدول ضرب الرقم 3 من 1 إلى 5 بحلقة.
2. اقرأ رقماً من المستخدم واطبع هل هو زوجي أم فردي.
3. اكتب برنامجاً يطبع الأعداد من 10 إلى 1 ثم كلمة "انطلق".
