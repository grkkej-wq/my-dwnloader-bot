"""
CyberNova — بوابة الأمن السيبراني (ملف واحد فقط، Flask فقط بدون مكتبات خارجية إضافية)
======================================================================================
يشتغل محليًا:      python3 app.py
جاهز لـ Google Cloud Run (يقرأ PORT من البيئة ويستمع على 0.0.0.0).

طبقات الحماية — كلها مكتوبة يدويًا بدون أي مكتبة أمان خارجية:
- CSRF token خاص بكل جلسة، يتحقق منه يدويًا في كل POST
- هيدرز أمان (CSP, X-Frame-Options, X-Content-Type-Options, Referrer-Policy, HSTS عند https)
- Rate limiting بسيط بالذاكرة (يمنع سبام نموذج التواصل)
- تعقيم المدخلات (إزالة أي HTML/سكربت من النصوص) بدون مكتبة bleach
- كوكيز آمنة: HttpOnly + SameSite + Secure (بالإنتاج)
- SECRET_KEY يُقرأ من متغير بيئة فقط، أبدًا مكتوب بالكود
"""
import os
import re
import time
import secrets
import logging
from collections import defaultdict, deque

from flask import Flask, request, redirect, url_for, flash, session, render_template_string, abort
from jinja2 import DictLoader
from werkzeug.security import generate_password_hash, check_password_hash

# ============================================================================
# 1) القوالب (HTML)
# ============================================================================

BASE_HTML = """
<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{% block title %}CyberNova — بوابة الأمن السيبراني{% endblock %}</title>
<meta name="description" content="موقع توعوي بنصائح الأمن السيبراني للمستخدمين والشركات الصغيرة.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Tajawal:wght@400;500;700;800&family=IBM+Plex+Mono:wght@500&display=swap" rel="stylesheet">
<style>{{ css|safe }}</style>
</head>
<body>
  <canvas id="starfield"></canvas>
  <div class="orbit-ring r1"></div>
  <div class="orbit-ring r2"></div>
  <div class="scan-sweep"></div>

  <nav>
    <div class="brand"><span class="brand-mark">🛡</span><span>CyberNova</span></div>
    <div class="links">
      {% for id, label, endpoint in nav %}
        <a href="{{ url_for(endpoint) }}" class="{{ 'active' if active == id else '' }}">{{ label }}</a>
      {% endfor %}
    </div>
  </nav>

  <main class="wrap">
    {% with messages = get_flashed_messages(with_categories=true) %}
      {% if messages %}
        {% for category, msg in messages %}
          <div class="flash {{ category }}" style="margin-top:24px;">{{ msg }}</div>
        {% endfor %}
      {% endif %}
    {% endwith %}
    {% block content %}{% endblock %}
  </main>

  <footer>© 2026 CyberNova — محتوى توعوي، وليس بديلًا عن استشارة أمنية متخصصة.</footer>
  <script>{{ js|safe }}</script>
</body>
</html>
"""

INDEX_HTML = """
{% extends "base.html" %}
{% block content %}
<section style="padding-top:40px;">
  <div class="card" style="max-width:640px;margin:0 auto;min-height:64px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;">
    <span style="color:var(--muted);font-size:12px;font-family:var(--font-mono);">© حقوقي: he67@</span>
    <a href="{{ url_for('owner_login') }}" class="btn ghost" style="padding:8px 16px;font-size:12px;">دخول المالك</a>
  </div>
</section>
<section class="hero">
  <span class="eyebrow">// حماية رقمية بلا تعقيد</span>
  <h1>ابقَ آمنًا في <span>عالم رقمي</span> مليء بالمخاطر</h1>
  <p class="sub">موقع توعوي يقدّم نصائح عملية وواضحة للأمن السيبراني، للأفراد وأصحاب المشاريع الصغيرة، بدون تعقيد تقني.</p>
  <div class="cta-row">
    <a href="{{ url_for('tips') }}" class="btn primary">تصفّح النصائح</a>
    <a href="{{ url_for('links') }}" class="btn ghost">روابط التواصل</a>
  </div>
</section>
<section>
  <div class="section-head">
    <h2>ليش الأمن السيبراني يهمك؟</h2>
    <p>أغلب الاختراقات ما تحتاج هاكر محترف — تحتاج فقط خطأ بسيط من المستخدم.</p>
  </div>
  <div class="grid">
    <div class="card"><span class="tag">// الواقع</span><h3>الهجمات تستهدف الأفراد أيضًا</h3><p>أغلب حوادث الاختراق تبدأ برسالة تصيّد بسيطة أو كلمة مرور ضعيفة، مو بالضرورة هجوم متقدم.</p></div>
    <div class="card"><span class="tag">// الحل</span><h3>عادات بسيطة = حماية كبيرة</h3><p>تفعيل التحقق الثنائي، تحديث الأجهزة، والحذر من الروابط يقلل معظم المخاطر الشائعة.</p></div>
    <div class="card"><span class="tag">// الاستمرارية</span><h3>الأمان عملية مستمرة</h3><p>ما فيه إجراء واحد يحميك للأبد — راجع إعداداتك الأمنية بشكل دوري.</p></div>
  </div>
</section>
{% endblock %}
"""

TIPS_HTML = """
{% extends "base.html" %}
{% block title %}نصائح الأمن السيبراني — CyberNova{% endblock %}
{% block content %}
<section style="padding-top:60px;">
  <div class="section-head">
    <h2>نصائح الأمن السيبراني</h2>
    <p>ست خطوات عملية تقلل فرصة تعرضك للاختراق أو سرقة بياناتك.</p>
  </div>
  <div class="grid">
    {% for t in tips %}
    <div class="card {{ t.cls }}">
      <span class="tag">{{ t.tag }}</span>
      <h3>{{ t.title }}</h3>
      <p>{{ t.body }}</p>
    </div>
    {% endfor %}
  </div>
</section>
{% endblock %}
"""

LINKS_HTML = """
{% extends "base.html" %}
{% block title %}روابط — CyberNova{% endblock %}
{% block content %}
<section style="padding-top:60px;">
  <div class="section-head"><h2>شبكاتي</h2><p>تابع التحديثات أو تواصل مباشرة.</p></div>
  <div class="grid" style="max-width:640px;margin:0 auto;">
    <div class="link-card">
      <div class="handle">@yourchannel // المجتمع</div>
      <h3>قناة تيليجرام</h3>
      <a href="#" class="btn primary">شاهد القناة</a>
    </div>
    <div class="link-card">
      <div class="handle">@yourprofile // للتواصل</div>
      <h3>ملف تعريف على تيليجرام</h3>
      <a href="{{ url_for('contact') }}" class="btn ghost">تواصل معي</a>
    </div>
  </div>
</section>
{% endblock %}
"""

CONTACT_HTML = """
{% extends "base.html" %}
{% block title %}تواصل — CyberNova{% endblock %}
{% block content %}
<section style="padding-top:60px;">
  <div class="section-head"><h2>تواصل معنا</h2><p>عندك سؤال أمني أو استفسار؟ راسلنا.</p></div>
  <form class="contact" method="POST" action="{{ url_for('contact') }}" novalidate>
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
    <div><label for="name">الاسم</label><input id="name" name="name" maxlength="80" required value="{{ old_name|default('') }}">
      {% if errors and errors.name %}<div class="flash err">{{ errors.name }}</div>{% endif %}</div>
    <div><label for="email">البريد الإلكتروني</label><input id="email" name="email" type="email" maxlength="120" required value="{{ old_email|default('') }}">
      {% if errors and errors.email %}<div class="flash err">{{ errors.email }}</div>{% endif %}</div>
    <div><label for="message">الرسالة</label><textarea id="message" name="message" rows="5" maxlength="1000" required>{{ old_message|default('') }}</textarea>
      {% if errors and errors.message %}<div class="flash err">{{ errors.message }}</div>{% endif %}</div>
    <button type="submit" class="btn primary">إرسال</button>
  </form>
</section>
{% endblock %}
"""

ERROR_404_HTML = """
{% extends "base.html" %}
{% block title %}الصفحة غير موجودة{% endblock %}
{% block content %}
<section class="hero">
  <span class="eyebrow">// 404</span>
  <h1>الصفحة غير <span>موجودة</span></h1>
  <p class="sub">الرابط اللي فتحته مو موجود. تأكد من العنوان أو ارجع للرئيسية.</p>
  <a href="{{ url_for('index') }}" class="btn primary">الرجوع للرئيسية</a>
</section>
{% endblock %}
"""

ERROR_429_HTML = """
{% extends "base.html" %}
{% block title %}طلبات كثيرة{% endblock %}
{% block content %}
<section class="hero">
  <span class="eyebrow">// 429</span>
  <h1>طلبات <span>كثيرة</span> جدًا</h1>
  <p class="sub">حاولت أكثر من مرة بوقت قصير. جرّب بعد دقيقة — هذا إجراء أمني يحمي الموقع من إساءة الاستخدام.</p>
  <a href="{{ url_for('index') }}" class="btn primary">الرجوع للرئيسية</a>
</section>
{% endblock %}
"""

ERROR_403_HTML = """
{% extends "base.html" %}
{% block title %}طلب مرفوض{% endblock %}
{% block content %}
<section class="hero">
  <span class="eyebrow">// 403</span>
  <h1>طلب <span>مرفوض</span></h1>
  <p class="sub">فشل التحقق الأمني من النموذج (CSRF). ارجع وحاول ترسل النموذج من جديد.</p>
  <a href="{{ url_for('contact') }}" class="btn primary">الرجوع لصفحة التواصل</a>
</section>
{% endblock %}
"""

OWNER_LOGIN_HTML = """
{% extends "base.html" %}
{% block title %}دخول المالك — CyberNova{% endblock %}
{% block content %}
<section style="padding-top:60px;">
  <div class="section-head"><h2>دخول المالك</h2><p>هذي الصفحة مخصصة لمالك الموقع فقط.</p></div>
  <form class="contact" method="POST" action="{{ url_for('owner_login') }}" novalidate>
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
    <div><label for="username">اسم المستخدم</label><input id="username" name="username" autocomplete="username" required></div>
    <div><label for="password">كلمة المرور</label><input id="password" name="password" type="password" autocomplete="current-password" required></div>
    <button type="submit" class="btn primary">دخول</button>
  </form>
</section>
{% endblock %}
"""

OWNER_DASHBOARD_HTML = """
{% extends "base.html" %}
{% block title %}لوحة المالك — CyberNova{% endblock %}
{% block content %}
<section class="hero">
  <span class="eyebrow">// منطقة خاصة</span>
  <h1>مرحبًا <span>يا مالك الموقع</span></h1>
  <p class="sub">هذي لوحة تحكم أساسية. أضف عليها لاحقًا أي أدوات إدارة تحتاجها.</p>
  <form method="POST" action="{{ url_for('owner_logout') }}">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
    <button type="submit" class="btn ghost">تسجيل الخروج</button>
  </form>
</section>
{% endblock %}
"""


# ============================================================================
# 2) التصميم (CSS)
# ============================================================================
CSS = """
:root{
  --bg:#05060a; --panel:#0d1017; --panel-2:#12161f; --line:#1e2430;
  --text:#e9edf6; --muted:#8b96ac; --accent:#6c8cff; --accent-2:#3ddc97;
  --warn:#ffb454; --danger:#ff5c72; --radius:14px;
  --font-display:'Tajawal',sans-serif; --font-mono:'IBM Plex Mono',monospace;
}
*{box-sizing:border-box;} html{scroll-behavior:smooth;}
body{margin:0;background:var(--bg);color:var(--text);font-family:var(--font-display);direction:rtl;overflow-x:hidden;position:relative;}
#starfield{position:fixed;inset:0;z-index:0;pointer-events:none;}
.orbit-ring{position:fixed;border:1px solid rgba(108,140,255,.18);border-radius:50%;pointer-events:none;z-index:0;}
.orbit-ring.r1{width:320px;height:320px;top:8%;left:-80px;}
.orbit-ring.r2{width:180px;height:180px;top:12%;right:6%;border-color:rgba(61,220,151,.25);animation:spin 40s linear infinite;}
.orbit-ring.r2::after{content:'';position:absolute;width:6px;height:6px;border-radius:50%;background:var(--accent-2);top:-3px;left:50%;box-shadow:0 0 12px var(--accent-2);}
@keyframes spin{to{transform:rotate(360deg);}}
.scan-sweep{position:fixed;top:-20%;right:-10%;width:60vmax;height:60vmax;z-index:0;pointer-events:none;border-radius:50%;
  background:conic-gradient(from 0deg, rgba(108,140,255,.16), transparent 25%);animation:sweep 6s linear infinite;filter:blur(2px);}
@keyframes sweep{to{transform:rotate(360deg);}}
.wrap{position:relative;z-index:1;max-width:1080px;margin:0 auto;padding:0 24px;}
nav{display:flex;align-items:center;justify-content:space-between;padding:18px 24px;border-bottom:1px solid var(--line);position:relative;z-index:2;backdrop-filter:blur(6px);}
.brand{display:flex;align-items:center;gap:10px;font-weight:800;}
.brand-mark{width:30px;height:30px;border-radius:8px;background:linear-gradient(135deg,var(--accent),var(--accent-2));display:flex;align-items:center;justify-content:center;font-size:16px;}
nav .links{display:flex;gap:28px;font-size:15px;color:var(--muted);}
nav .links a{color:var(--muted);text-decoration:none;transition:color .2s;}
nav .links a.active, nav .links a:hover{color:var(--text);}
.hero{padding:110px 0 70px;text-align:center;position:relative;z-index:1;}
.eyebrow{font-family:var(--font-mono);font-size:12px;letter-spacing:.12em;color:var(--accent-2);border:1px solid rgba(61,220,151,.3);padding:5px 14px;border-radius:999px;display:inline-block;margin-bottom:22px;}
.hero h1{font-size:clamp(38px,7vw,64px);margin:0 0 14px;font-weight:800;line-height:1.15;}
.hero h1 span{color:var(--accent);}
.hero p.sub{color:var(--muted);font-size:18px;max-width:560px;margin:0 auto 30px;}
.hero .cta-row{display:flex;gap:14px;justify-content:center;flex-wrap:wrap;}
.btn{display:inline-flex;align-items:center;gap:8px;padding:12px 22px;border-radius:999px;font-weight:700;font-size:14px;text-decoration:none;border:1px solid var(--line);color:var(--text);background:var(--panel-2);transition:transform .15s, border-color .2s;}
.btn:hover{transform:translateY(-2px);border-color:var(--accent);}
.btn.primary{background:linear-gradient(135deg,var(--accent),#4b6be0);border:none;}
.btn.ghost{background:transparent;}
section{padding:70px 0;position:relative;z-index:1;}
.section-head{text-align:center;margin-bottom:44px;}
.section-head h2{font-size:clamp(26px,4vw,38px);margin:0 0 10px;}
.section-head p{color:var(--muted);margin:0;}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:18px;}
.card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:26px;transition:border-color .2s, transform .2s;}
.card:hover{border-color:var(--accent);transform:translateY(-3px);}
.card .tag{font-family:var(--font-mono);font-size:11px;color:var(--accent-2);letter-spacing:.08em;margin-bottom:10px;display:block;}
.card h3{margin:0 0 10px;font-size:18px;}
.card p{color:var(--muted);font-size:14px;line-height:1.8;margin:0;}
.card.danger .tag{color:var(--danger);}
.card.warn .tag{color:var(--warn);}
.link-card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:30px 24px;text-align:center;}
.link-card .handle{color:var(--muted);font-family:var(--font-mono);font-size:12px;margin-bottom:10px;}
.link-card h3{margin:0 0 18px;font-size:19px;}
form.contact{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:30px;max-width:520px;margin:0 auto;display:grid;gap:14px;}
form.contact label{font-size:13px;color:var(--muted);display:block;margin-bottom:6px;}
form.contact input, form.contact textarea{width:100%;background:var(--panel-2);border:1px solid var(--line);color:var(--text);border-radius:10px;padding:12px 14px;font-family:var(--font-display);font-size:14px;}
form.contact input:focus, form.contact textarea:focus{outline:2px solid var(--accent);border-color:transparent;}
.flash{padding:12px 16px;border-radius:10px;font-size:14px;margin-bottom:16px;}
.flash.ok{background:rgba(61,220,151,.12);border:1px solid rgba(61,220,151,.4);color:var(--accent-2);}
.flash.err{background:rgba(255,92,114,.12);border:1px solid rgba(255,92,114,.4);color:var(--danger);}
footer{text-align:center;padding:34px 0;color:var(--muted);font-size:13px;border-top:1px solid var(--line);position:relative;z-index:1;}
@media (max-width:640px){nav .links{gap:16px;font-size:13px;} .hero{padding:80px 0 50px;}}
@media (prefers-reduced-motion: reduce){.orbit-ring.r2, .scan-sweep{animation:none;}}

.tap-ping{
  position:fixed; z-index:9999; pointer-events:none;
  width:14px; height:14px; margin:-7px 0 0 -7px;
  border-radius:50%; border:2px solid var(--accent-2);
  box-shadow:0 0 12px var(--accent-2);
  animation:ping-out .7s ease-out forwards;
}
@keyframes ping-out{
  0%{ transform:scale(0.4); opacity:.9; }
  100%{ transform:scale(6); opacity:0; }
}
@media (prefers-reduced-motion: reduce){ .tap-ping{ animation:none; display:none; } }
"""

# ============================================================================
# 3) الأنيميشن (JS)
# ============================================================================
JS = """
(function () {
  const canvas = document.getElementById('starfield');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let stars = [];
  function resize() {
    canvas.width = window.innerWidth;
    canvas.height = document.body.scrollHeight;
    const count = Math.floor((canvas.width * canvas.height) / 9000);
    stars = Array.from({ length: count }, () => ({
      x: Math.random() * canvas.width, y: Math.random() * canvas.height,
      r: Math.random() * 1.4 + 0.2, tw: Math.random() * Math.PI * 2,
      speed: Math.random() * 0.015 + 0.005
    }));
  }
  function draw() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#e9edf6';
    for (const s of stars) {
      const alpha = reduced ? 0.6 : 0.35 + Math.abs(Math.sin(s.tw)) * 0.65;
      ctx.globalAlpha = alpha;
      ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2); ctx.fill();
      if (!reduced) s.tw += s.speed;
    }
    ctx.globalAlpha = 1;
    if (!reduced) requestAnimationFrame(draw);
  }
  window.addEventListener('resize', resize);
  resize(); draw();
})();

(function () {
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduced) return;
  function spawnPing(x, y) {
    const ping = document.createElement('div');
    ping.className = 'tap-ping';
    ping.style.left = x + 'px';
    ping.style.top = y + 'px';
    document.body.appendChild(ping);
    ping.addEventListener('animationend', () => ping.remove());
  }
  document.addEventListener('pointerdown', (e) => spawnPing(e.clientX, e.clientY));
})();
"""

# ============================================================================
# 4) تطبيق Flask + طبقات الأمان اليدوية
# ============================================================================
app = Flask(__name__)
app.jinja_loader = DictLoader({
    "base.html": BASE_HTML,
    "index.html": INDEX_HTML,
    "tips.html": TIPS_HTML,
    "links.html": LINKS_HTML,
    "contact.html": CONTACT_HTML,
    "404.html": ERROR_404_HTML,
    "429.html": ERROR_429_HTML,
    "403.html": ERROR_403_HTML,
    "owner_login.html": OWNER_LOGIN_HTML,
    "owner_dashboard.html": OWNER_DASHBOARD_HTML,
})

IS_PROD = os.environ.get("FLASK_ENV") == "production"

app.config["SECRET_KEY"] = os.environ.get("SESSION_SECRET") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=IS_PROD,
    PERMANENT_SESSION_LIFETIME=1800,
    MAX_CONTENT_LENGTH=1 * 1024 * 1024,  # 1MB request cap
)

logging.basicConfig(level=logging.INFO)
log = app.logger

# ---------------------------------------------------------------------------
# بيانات دخول المالك — تُقرأ من متغيرات البيئة في الإنتاج، أبدًا مكتوبة بالكود.
# لو ما ضبطت OWNER_PASSWORD_HASH، يتولّد كلمة مرور عشوائية وتُطبع بسجل السيرفر
# فقط (مو بأي صفحة) لتستخدمها وقت التطوير المحلي.
# ---------------------------------------------------------------------------
OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "admin")
_OWNER_PASSWORD_HASH = os.environ.get("OWNER_PASSWORD_HASH")
if not _OWNER_PASSWORD_HASH:
    _dev_password = secrets.token_urlsafe(9)
    _OWNER_PASSWORD_HASH = generate_password_hash(_dev_password)
    log.warning(
        "OWNER_PASSWORD_HASH غير مضبوط — كلمة مرور مؤقتة للتطوير المحلي فقط | "
        "المستخدم: %s | كلمة المرور: %s | غيّرها بمتغيرات بيئة قبل النشر الحقيقي.",
        OWNER_USERNAME, _dev_password,
    )

NAV_LINKS = [
    ("home", "الرئيسية", "index"),
    ("tips", "نصائح أمنية", "tips"),
    ("links", "روابط", "links"),
    ("contact", "تواصل", "contact"),
]

TIPS = [
    {"tag": "01 // كلمات المرور", "title": "استخدم كلمة مرور قوية وفريدة",
     "body": "لا تكرر نفس كلمة المرور بين المواقع. استخدم مدير كلمات مرور لتوليد كلمات معقدة وحفظها بأمان.", "cls": ""},
    {"tag": "02 // المصادقة", "title": "فعّل المصادقة الثنائية (2FA)",
     "body": "أضف طبقة تحقق ثانية (تطبيق مصادقة أو مفتاح أمان) لحساباتك المهمة حتى لو سُرقت كلمة المرور.", "cls": ""},
    {"tag": "03 // تحذير", "title": "احذر رسائل التصيّد (Phishing)",
     "body": "لا تضغط على روابط مجهولة أو تدخل بياناتك في صفحات تصلك عبر رسائل غير متوقعة. تحقق من النطاق دائمًا.", "cls": "danger"},
    {"tag": "04 // التحديثات", "title": "حدّث أجهزتك وتطبيقاتك باستمرار",
     "body": "التحديثات تغلق ثغرات أمنية معروفة. تفعيل التحديث التلقائي يقلل فرص استغلال الثغرات ضدك.", "cls": ""},
    {"tag": "05 // الشبكات", "title": "تجنّب الواي فاي العام للعمليات الحساسة",
     "body": "لا تدخل لحساباتك البنكية عبر شبكات واي فاي عامة غير موثوقة إلا باستخدام VPN موثوق.", "cls": "warn"},
    {"tag": "06 // النسخ الاحتياطي", "title": "احتفظ بنسخة احتياطية دوريًا",
     "body": "نسخ احتياطية منتظمة (سحابية أو محلية مشفّرة) تحميك من برمجيات الفدية وفقدان البيانات.", "cls": ""},
]

# ---------------------------------------------------------------------------
# طبقة CSRF يدوية (بدون Flask-WTF)
# ---------------------------------------------------------------------------
def get_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return session["csrf_token"]


def verify_csrf():
    token = session.get("csrf_token")
    submitted = request.form.get("csrf_token")
    if not token or not submitted or not secrets.compare_digest(token, submitted):
        abort(403)

# ---------------------------------------------------------------------------
# طبقة Rate limiting يدوية بالذاكرة (بدون Flask-Limiter)
# ---------------------------------------------------------------------------
_hits = defaultdict(deque)
RATE_LIMIT = 5          # عدد الطلبات المسموحة
RATE_WINDOW = 60         # خلال كم ثانية


def rate_limited(key: str) -> bool:
    now = time.time()
    q = _hits[key]
    while q and now - q[0] > RATE_WINDOW:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        return True
    q.append(now)
    return False

# ---------------------------------------------------------------------------
# طبقة تعقيم مدخلات يدوية (بدون bleach)
# ---------------------------------------------------------------------------
_TAG_RE = re.compile(r"<[^>]*>")


def clean(text: str) -> str:
    text = _TAG_RE.sub("", text or "")
    return text.strip()[:1000]


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def render(template_name, **ctx):
    return render_template_string(
        app.jinja_loader.mapping[template_name], css=CSS, js=JS, nav=NAV_LINKS, **ctx
    )


@app.after_request
def add_security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    resp.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "style-src 'self' fonts.googleapis.com 'unsafe-inline'; "
        "font-src 'self' fonts.gstatic.com; "
        "script-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:;"
    )
    if IS_PROD:
        resp.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
    return resp


@app.route("/")
def index():
    return render("index.html", active="home")


@app.route("/tips")
def tips():
    return render("tips.html", active="tips", tips=TIPS)


@app.route("/links")
def links():
    return render("links.html", active="links")


@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        if rate_limited(request.remote_addr or "unknown"):
            abort(429)
        verify_csrf()

        name = clean(request.form.get("name", ""))
        email = clean(request.form.get("email", ""))
        message = clean(request.form.get("message", ""))
        errors = {}

        if len(name) < 2:
            errors["name"] = "الاسم لازم يكون حرفين على الأقل."
        if not EMAIL_RE.match(email):
            errors["email"] = "البريد الإلكتروني غير صالح."
        if len(message) < 5:
            errors["message"] = "الرسالة قصيرة جدًا."

        if errors:
            return render("contact.html", active="contact", csrf_token=get_csrf_token(),
                           errors=errors, old_name=name, old_email=email, old_message=message)

        log.info("New contact message received from %s", email)
        flash("تم استلام رسالتك بنجاح، بنرد عليك قريبًا.", "ok")
        return redirect(url_for("contact"))

    return render("contact.html", active="contact", csrf_token=get_csrf_token())


@app.errorhandler(404)
def not_found(e):
    return render("404.html", active=""), 404


@app.errorhandler(429)
def ratelimited(e):
    return render("429.html", active=""), 429


@app.errorhandler(403)
def forbidden(e):
    return render("403.html", active=""), 403


@app.route("/owner-login", methods=["GET", "POST"])
def owner_login():
    if request.method == "POST":
        if rate_limited("login:" + (request.remote_addr or "unknown")):
            abort(429)
        verify_csrf()

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        # مقارنة زمن ثابت + هاش لكلمة المرور لمنع هجمات التوقيت وتخمين كلمة المرور
        valid_user = secrets.compare_digest(username, OWNER_USERNAME)
        valid_pass = check_password_hash(_OWNER_PASSWORD_HASH, password)

        if valid_user and valid_pass:
            session.clear()
            session["is_owner"] = True
            session.permanent = True
            flash("تم تسجيل الدخول بنجاح.", "ok")
            return redirect(url_for("owner_dashboard"))

        flash("بيانات الدخول غير صحيحة.", "err")

    return render("owner_login.html", active="", csrf_token=get_csrf_token())


@app.route("/owner-dashboard")
def owner_dashboard():
    if not session.get("is_owner"):
        return redirect(url_for("owner_login"))
    return render("owner_dashboard.html", active="", csrf_token=get_csrf_token())


@app.route("/owner-logout", methods=["POST"])
def owner_logout():
    verify_csrf()
    session.clear()
    flash("تم تسجيل الخروج.", "ok")
    return redirect(url_for("index"))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=not IS_PROD, host="0.0.0.0", port=port)
