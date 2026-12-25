---
title: 09-sql-databases
topic: python
level: 3
license: CC0-1.0
source: NEXUS curriculum (original text)
---

# SQL وقواعد البيانات

الجدول صفوف وأعمدة. المفتاح الأساسي يميز كل صف. الفهرس يسرّع البحث في عمود.

```sql
CREATE TABLE items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  done INTEGER NOT NULL DEFAULT 0
);

INSERT INTO items (title) VALUES ('مهمة');
SELECT id, title FROM items WHERE done = 0 ORDER BY id DESC;
UPDATE items SET done = 1 WHERE id = 1;
DELETE FROM items WHERE id = 2;
```

من بايثون استخدم `sqlite3` مع استعلامات مُعاملة، وهي الطريقة التي تمنع حقن SQL:

```python
conn.execute("INSERT INTO items (title) VALUES (?)", (title,))
row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
```

قواعد:
- لا تدمج نص المستخدم في الاستعلام أبداً.
- اعمل commit بعد الكتابة، واقرأ داخل `try` لتفادي فقد الاتصال.
- خزّن التواريخ كنص ISO 8601 ليكون الترتيب صحيحاً.
- الفهرسة على الأعمدة التي تبحث بها كثيراً، لا على كل الأعمدة.
- Transaction تعني: كل العمليات تنجح أو لا شيء، وهي ضرورية عند نقل مبلغ أو تعديل
  عدة جداول معاً.

تمارين:
1. أنشئ جدولاً واكتب ثلاث عمليات إدراج ثم استعلاماً يعيد غير المكتمل فقط.
2. اكتب دالة تبحث بالعنوان باستخدام استعلام مُعامل.
3. احذف صفاً وأعد قراءته للتأكد من أنه لم يعد موجوداً.
