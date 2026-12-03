# refine_image

برنامج لويندوز يكبّر الصور ويزيد وضوحها بالذكاء الاصطناعي. يقبل صورة أو مجلد صور أو ملف PDF، ويُخرج صورًا مكبّرة حتى 4 أضعاف.

مجّاني ومفتوح المصدر.

## ما يفعله

- **PDF:** يُخرج كل صفحة صورةً. إن كانت الصفحة صورة واحدة فوقها طبقات، يأخذ بكسلات الصورة الأصلية كما هي دون إعادة رسم، ويدمج فوقها الطبقات، فلا يدخل تنعيم قبل التكبير.
- **التكبير:** بمحرّك Real-ESRGAN على كرت الشاشة، بثلاثة نماذج يختار منها المستخدم.
- **الإخراج:** PNG بلا ضغط، أو JPEG بجودة عالية.

## المتطلبات

- Windows 10 أو 11، 64-bit.
- كرت شاشة يدعم Vulkan.

## التشغيل من المصدر

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
powershell -File tools\fetch_engine.ps1
.venv\Scripts\python -m refine_image
```

طريقة بناء الملف التنفيذي في `HOW-TO-BUILD.md` (يُكتب لاحقًا).

## الرخص

كود المشروع برخصة MIT. والمكوّنات المضمّنة برخصها: Real-ESRGAN (BSD-3-Clause)، pypdfium2 وPDFium (BSD-3-Clause / Apache-2.0)، Pillow (MIT-CMU)، PySide6 (LGPL-3.0).
