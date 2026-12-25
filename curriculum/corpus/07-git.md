---
title: 07-git
topic: python
level: 2
license: CC0-1.0
source: NEXUS curriculum (original text)
---

# Git

Git يسجّل تاريخ مشروعك. المفاهيم الأساسية: المستودع، الـ commit، الفرع، والدمج.

```
git init
git add .
git commit -m "first version"
git log --oneline
git diff
```

الـ commit لقطة كاملة لمشروعك في لحظة، ورسالته تشرح لماذا تغيّر الشيء لا ماذا تغيّر
فقط. اجعل الرسالة قصيرة ومحددة: "add login form" أفضل من "updates".

الفروع تسمح بتجربة تغيير دون تعريض النسخة العاملة للخطر:

```
git checkout -b feature-login
# عمل التغييرات
git add .
git commit -m "add login form"
git checkout main
git merge feature-login
```

قواعد عملية:
- اعمل commit صغيراً ومترابطاً، لا عملاً لأسبوع في commit واحد.
- لا تُدخل كلمات مرور أو مفاتيح في المستودع، فحذفها لاحقاً لا يمحوها من التاريخ.
- اقرأ `git diff` قبل كل commit.
- إن ظهر تعارض أثناء الدمج، فالمطلوب قرارك في السطور المتعارضة، ثم `git add` ثم commit.

تمارين:
1. أنشئ مستودعاً وأضف ملفاً واعمل أول commit.
2. عدّل الملف واعرض الفرق قبل الـ commit.
3. أنشئ فرعاً، عدّل فيه، ثم ادمجه في main.
