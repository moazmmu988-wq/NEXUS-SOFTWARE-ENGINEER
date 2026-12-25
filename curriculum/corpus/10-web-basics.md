---
title: 10-web-basics
topic: python
level: 2
license: CC0-1.0
source: NEXUS curriculum (original text)
---

# الويب: HTML وCSS وJavaScript

HTML يبني الهيكل، CSS يحدد الشكل، JavaScript يضيف السلوك.

```html
<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>مهامي</title>
</head>
<body>
  <h1>مهامي</h1>
  <ul id="items"></ul>
  <script src="app.js"></script>
</body>
</html>
```

```css
body { margin: 0; font-family: system-ui, sans-serif; background: #0b0f19; color: #e8eefc; }
ul { list-style: none; padding: 0; }
li { padding: 10px; background: #111726; border-radius: 10px; margin-bottom: 8px; }
```

```javascript
const items = JSON.parse(localStorage.getItem("items") || "[]");
const list = document.getElementById("items");
for (const item of items) {
  const li = document.createElement("li");
  li.textContent = item.title;
  list.appendChild(li);
}
```

قواعد:
- `dir="rtl"` و`lang="ar"` ضروريان لواجهة عربية سليمة.
- `meta viewport` ضروري ليظهر الموقع صحيحاً على الهاتف.
- لا تعرض نص المستخدم بـ `innerHTML`، استخدم `textContent` لتجنب حقن HTML.
- المتصفح لا يحمي بياناتك: لا تضع فيه مفاتيح أو أسراراً.
- اختبر على عرض هاتف صغير قبل أن تعتبر الواجهة جاهزة.

تمارين:
1. أنشئ صفحة فيها عنوان وحقل إدخال وزر يضيف العنصر إلى قائمة.
2. خزّن القائمة في localStorage واستعدها بعد إعادة التحميل.
3. أضف بحثاً يصفّي العناصر أثناء الكتابة.
