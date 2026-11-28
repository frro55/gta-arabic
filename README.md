# ترجمة GTA العربية الحيّة 🎮🇸🇦

نظام مجاني يترجم نصوص GTA على البلايستيشن للعربي ويعرضها فوق الشاشة على التلفزيون.

- **اللابتوب** (`/laptop`): يقرأ شاشة PS Remote Play، يستخرج النص الإنجليزي، يترجمه، ويرسله للتلفزيون.
- **التلفزيون** (`/tv`): تطبيق Android TV يرسم الترجمة فوق مدخل HDMI حق البلايستيشن.

> الحالة الحالية: **المرحلة 1** — تطبيق التلفزيون + زر "إرسال نص تجريبي" من اللابتوب.

---

## 1) رفع المشروع على GitHub (مرة وحدة)

1. سوّ ريبو جديد **Public** في GitHub (مثلاً `gta-arabic`).
2. من مجلد المشروع:
   ```powershell
   git init -b main
   git add .
   git commit -m "Milestone 1"
   git remote add origin https://github.com/<user>/gta-arabic.git
   git push -u origin main
   ```

## 2) مفتاح توقيع التطبيق (مرة وحدة)

المفتاح جاهز في المجلد `gta-arabic-keystore` على سطح المكتب (**خارج** الريبو، لا ترفعه أبداً، واحتفظ بنسخة منه — لو ضاع ما تقدر تحدّث التطبيق إلا بحذفه وتثبيته من جديد).

1. افتح `github-secrets.txt` اللي في نفس المجلد.
2. في GitHub: **Settings → Secrets and variables → Actions → New repository secret**.
3. أضف الأربعة: `KEY_ALIAS` و `KEYSTORE_PASSWORD` و `KEY_PASSWORD` و `KEYSTORE_BASE64` (انسخ القيمة كاملة).

## 3) بناء الـ APK

كل ما تسوي تاق يبدأ بـ `v` ينبني التطبيق تلقائي وينرفع على Releases:
```powershell
git tag v0.1.0
git push origin v0.1.0
```
بعد ~5 دقايق يصير الرابط هذا شغّال دايماً (آخر نسخة):
```
https://github.com/<user>/gta-arabic/releases/latest/download/app.apk
```

## 4) تثبيت التطبيق على التلفزيون

1. ثبّت تطبيق **Downloader** (من AFTVnews) من متجر Google Play على التلفزيون.
2. فعّل التثبيت من مصادر غير معروفة: **الإعدادات → الخصوصية/التطبيقات → الأمان → مصادر غير معروفة → Downloader ✅**.
3. (اختياري) اختصر الرابط: ادخل [aftv.news](https://aftv.news) وحط رابط الـ APK فوق، يعطيك رقم قصير تكتبه في Downloader بدل الرابط الطويل.
4. افتح Downloader، اكتب الرابط أو الرقم، وثبّت.
5. افتح **ترجمة GTA** من شاشة التلفزيون الرئيسية واضغط **منح صلاحية الظهور فوق التطبيقات** وفعّلها.

### لو شاشة الصلاحية مخفية (بعض أجهزة Google TV)
1. **الإعدادات → النظام → حول → اضغط "إصدار نظام Android TV" ٧ مرات** لتفعيل خيارات المطوّر.
2. **خيارات المطوّر → تصحيح الأخطاء عبر الشبكة (ADB)** ✅.
3. من اللابتوب (بعد تثبيت [Platform Tools](https://developer.android.com/tools/releases/platform-tools)):
   ```powershell
   adb connect <TV_IP>
   adb shell appops set com.gtaarabic.overlay SYSTEM_ALERT_WINDOW allow
   ```

## 5) تجربة المرحلة 1

1. على التلفزيون: افتح التطبيق، اضغط **اختبار النص العربي** — لازم يطلع نص عربي ٨ ثواني.
2. حوّل التلفزيون لمدخل HDMI حق البلايستيشن.
3. على اللابتوب:
   ```powershell
   cd laptop
   python -m venv .venv
   .\.venv\Scripts\pip install -r requirements.txt
   .\.venv\Scripts\python app.py
   ```
4. اضغط **بحث تلقائي** (أو اكتب الـ IP اللي يطلع في تطبيق التلفزيون) ثم **إرسال نص تجريبي**.
5. لازم تشوف العربي فوق صورة البلايستيشن ✅

> لو ما ظهر شي: Windows ممكن يسأل عن الجدار الناري أول مرة — اختر **السماح على الشبكات الخاصة**. وتأكد اللابتوب والتلفزيون على نفس الراوتر.

### تجربة بدون تلفزيون
```powershell
.\.venv\Scripts\python tools\fake_tv.py
```
وفي البرنامج حط IP: `127.0.0.1` — الرسائل تنطبع في الطرفية.

---

## البروتوكول (JSON عبر WebSocket على المنفذ 8765)
```json
{"type":"update","region":"dialogue|notification|phone","text":"...","rect":[x,y,w,h],"style":{"fontSize":32,"bgOpacity":0.6,"color":"#FFFFFF"}}
{"type":"clear","region":"dialogue"}
{"type":"ping"}
```
`rect` نسبي (0–1) من حجم الشاشة. الاكتشاف التلقائي: UDP broadcast على المنفذ 8766.

الخط المستخدم: [Cairo](https://fonts.google.com/specimen/Cairo) (رخصة OFL).
