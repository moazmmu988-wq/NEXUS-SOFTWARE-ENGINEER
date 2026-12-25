---
title: 02-data-structures
topic: python
level: 2
license: CC0-1.0
source: NEXUS curriculum (original text)
---

# هياكل البيانات

أربعة هياكل تكفي معظم العمل اليومي:

- `list`: مرتّبة وقابلة للتغيير. `items.append(x)` تضيف، و`items[0]` تقرأ.
- `dict`: مفتاح إلى قيمة. البحث بالمفتاح سريع مهما كبر القاموس.
- `tuple`: مرتّبة وغير قابلة للتغيير، مناسبة للقيم الثابتة مثل الإحداثيات.
- `set`: بلا ترتيب وبلا تكرار، ممتازة لإزالة التكرار وللعضوية.

```python
items = [1, 2, 3]
items.append(4)
first = items[0]

user = {"name": "Moaz", "age": 21}
user["city"] = "Cairo"
age = user.get("age", 0)

point = (3, 5)
unique = set([1, 1, 2, 2, 3])
print(len(items), age, point[0], unique)
```

التكرار على قاموس يعطي المفاتيح. للقيم استخدم `.values()`، وللاثنين `.items()`.

الـ comprehension تبني قائمة بسطر:

```python
squares = [n * n for n in range(5)]
even_squares = [n * n for n in range(10) if n % 2 == 0]
```

قاعدة عملية: إن كنت تبحث عن عنصر داخل قائمة كبيرة مراراً، فالقاموس أو الـ set
أسرع بكثير، لأن البحث فيهما لا يمر على كل العناصر.

تمارين:
1. خزّن أسماء خمسة أشخاص في قائمة ثم اطبعها مرتّبة.
2. احسب عدد تكرار كل كلمة في جملة باستخدام قاموس.
3. احذف التكرار من قائمة مع الحفاظ على الترتيب.
