# NyxLearn

منصة تعلم عربية تعمل محليًا من المتصفح، مع خيارات تغليف Windows وAndroid ومزامنة اختيارية عبر Supabase.

## المحتوى الحالي

- 115 خطوة تعليمية ومحاكاة موزعة على 11 مسارًا.
- 159 سؤال اختبار.
- 12 لابًا تفاعليًا محاكى.
- مسارات JavaScript وHTML وBash وLinux وPython وC وأساسيات أمن الويب.

> اللابات الأمنية الحالية محاكاة داخل المتصفح. لا تتصل بأهداف خارجية ولا تشغّل أوامر أو شفرات يقدمها المستخدم.

## مصدر الحقيقة

- `src/app.html`: قالب الواجهة ومنطق التطبيق.
- `src/content/`: ملفات الدروس الأصلية.
- `src/build.py`: تجميع المحتوى والتحقق من سلامته قبل البناء.
- `web/index.html`: نسخة الويب المولّدة؛ لا تعدّلها يدويًا.
- `supabase/schema.sql`: جدول التقدم وسياسات الوصول.

## المتطلبات

- Python 3.10 أو أحدث لبناء نسخة الويب وتشغيل اختبارات المحتوى.
- Node.js 22 وnpm لتشغيل اختبارات الواجهة وبناء حزم Electron.
- Java 17 وAndroid SDK لبناء Android محليًا؛ GitHub Actions يجهز البيئة السحابية.

## التطوير والاختبار

```bash
python src/build.py
python -m unittest discover -s tests -v
npm install
npm test
```

بعد توليد `web/index.html` بالأمر `python src/build.py`، افتح الملف في متصفح حديث أو شغّل خادمًا محليًا من مجلد المشروع:

```bash
python -m http.server 8000
```

ثم افتح `http://localhost:8000/web/`.

## بناء Windows

```bash
npm install
npm run win
```

يتم وضع ملف Portable EXE في مجلد `dist/`.

## بناء Android

يتولى GitHub Actions إنشاء مشروع Capacitor ثم بناء APK تجريبي. هذا ليس إصدارًا موقعًا للنشر على متجر التطبيقات.

## مزامنة Supabase (اختيارية)

1. أنشئ مشروع Supabase.
2. نفّذ `supabase/schema.sql` في SQL Editor.
3. أنشئ حسابًا من Supabase Authentication.
4. استخدم Project URL وPublishable/anon key في شاشة المزامنة.

**مهم:** مفتاح Publishable/anon مخصص للاستخدام في الواجهة، لكنه لا يحل محل سياسات RLS. لا تضع `service_role` أو أي مفتاح سري في التطبيق أو Git. لا تُفعّل المزامنة قبل التأكد من تطبيق سياسات الملكية على بيانات كل مستخدم.

## حدود الإصدار الحالي

- التقدم المحلي يُحفظ في `localStorage` الخاص بالمتصفح/الجهاز.
- تشغيل كود Python أو C أو JavaScript المقدم من المتعلم غير متاح في هذا الإصدار؛ اللابات الحالية محاكاة بقواعد تحقق محددة.
- لا يُعد نجاح اختبارات البناء بديلًا عن تجربة فعلية على أجهزة Windows وAndroid أو إعداد مشروع Supabase حقيقي.
- إصدار Android الحالي تجريبي Debug APK، وليس حزمة موقعة للنشر.
