---
title: 05-files-json
topic: python
level: 2
license: CC0-1.0
source: NEXUS curriculum (original text)
---

# الملفات و JSON

افتح الملف داخل `with` لضمان إغلاقه حتى عند حدوث خطأ.

```python
from pathlib import Path

path = Path("notes.txt")
path.write_text("سطر أول\nسطر ثاني\n", encoding="utf-8")
text = path.read_text(encoding="utf-8")
print(len(text.splitlines()))
```

JSON صيغة نصية للبيانات، مبنية على القواميس والقوائم، وتُستخدم في الواجهات
والملفات:

```python
import json

data = {"items": [{"id": 1, "title": "مهمة"}], "count": 1}
text = json.dumps(data, ensure_ascii=False, indent=2)
loaded = json.loads(text)
print(loaded["items"][0]["title"])
```

قواعد عملية:
- حدد `encoding="utf-8"` دائماً، خصوصاً مع النص العربي.
- `json.dumps(..., ensure_ascii=False)` يحفظ العربية كما هي.
- اقرأ JSON داخل `try/except json.JSONDecodeError`، لأن الملف قد يكون تالفاً.
- اكتب الملفات الكبيرة سطراً سطراً بدل تحميلها كلها في الذاكرة.

CSV مناسب للجداول البسيطة، واستخدم وحدة `csv` القياسية بدل تقسيم النص على الفاصلة،
لأن الحقول قد تحتوي فواصل داخل علامات تنصيص.

تمارين:
1. اكتب برنامجاً يقرأ ملف JSON ويطبع عدد عناصره.
2. احفظ قائمة مهام في ملف JSON ثم أعد قراءتها واطبعها.
3. اقرأ ملف CSV واطبع مجموع عمود رقمي.
