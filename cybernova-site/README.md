# CyberNova — بوابة الأمن السيبراني

موقع توعوي بالأمن السيبراني (Flask بملف واحد، بدون مكتبات أمان خارجية — كل الحماية مكتوبة يدويًا).

## التشغيل محليًا

```bash
pip install -r requirements.txt
python3 app.py
```

## متغيرات البيئة المطلوبة بالإنتاج

| المتغير | الوصف |
|---|---|
| `SESSION_SECRET` | مفتاح تشفير الجلسات (Flask secret key) |
| `OWNER_USERNAME` | اسم مستخدم لوحة المالك |
| `OWNER_PASSWORD_HASH` | هاش كلمة مرور لوحة المالك (يُولّد بـ `werkzeug.security.generate_password_hash`) |
| `FLASK_ENV` | اضبطه `production` بالاستضافة الحقيقية (يفعّل كوكيز Secure و HSTS) |
| `PORT` | يوفّره مزود الاستضافة تلقائيًا |

## تسجيل دخول المالك

من الصفحة الرئيسية اضغط "دخول المالك"، أو زر مباشرة `/owner-login`.
