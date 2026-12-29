"""Arabic (ar) localization catalog.

RTL rules applied throughout (see :mod:`app.bot.i18n.bidi`):

* Every line starts with an Arabic word, or an emoji immediately followed by an
  Arabic word, so Telegram sets the paragraph base direction to RTL.
* Every dynamic Latin value (URL, masked key, ``IP:PORT``, model ID, number with
  a unit) is wrapped in ``\\u2066 … \\u2069`` LTR isolates by the renderer.
* Terminology is modern developer Arabic, not literal translation.
"""

from __future__ import annotations

AR: dict[str, str] = {
    # ── common ────────────────────────────────────────────────
    "common.cancel": "❌ إلغاء",
    "common.back": "🔙 رجوع",
    "common.yes": "نعم",
    "common.no": "لا",
    "common.none": "—",
    "common.direct": "— اتصال مباشر —",
    "common.not_found": "غير موجود.",
    "common.not_found_key": "المفتاح غير موجود.",
    "common.not_found_provider": "المزود غير موجود.",
    "common.not_found_model": "النموذج غير موجود.",
    "common.not_found_proxy": "البروكسي غير موجود.",
    "common.deleted": "تم الحذف",
    "common.removed": "تمت الإزالة",
    "common.already_gone": "⚠️ لم يعد موجودًا.",
    "common.cancelled": "❌ <b>تم الإلغاء.</b> لم يتم تغيير أي شيء.",
    "common.provider_gone": "❌ المزود لم يعد موجودًا.",
    "common.unknown_error": "خطأ غير معروف",
    "common.separator": "━━━━━━━━━━━━━━━━━━━━",

    # ── statuses ──────────────────────────────────────────────
    "status.active": "🟢 نشط",
    "status.inactive": "🔴 متوقف",
    "status.disabled": "🔴 معطّل",
    "status.rate_limited": "🟡 محدود المعدل",
    "status.failed": "🔴 فاشل",
    "status.available": "🟢 متاح",
    "status.assigned": "🔗 مُخصَّص",
    "status.enabled": "🟢 مُفعَّل",

    # ── strategies ────────────────────────────────────────────
    "strategy.sequential": "تسلسلي (تبديل تلقائي عند الفشل)",
    "strategy.round_robin": "دوري (توزيع بالتساوي)",
    "strategy.sequential.btn": "1️⃣ تسلسلي (تبديل تلقائي عند الفشل)",
    "strategy.round_robin.btn": "2️⃣ دوري (توزيع بالتساوي)",

    # ── menu ──────────────────────────────────────────────────
    "menu.providers": "🔌 المزودون",
    "menu.gateway_keys": "🔑 مفاتيح البوابة الموحدة",
    "menu.proxies": "🌐 البروكسيات",
    "menu.dashboard": "📊 لوحة المعلومات",
    "menu.admins": "👮 المشرفون",
    "menu.gateway_info": "🌐 معلومات البوابة",
    "menu.backup": "📦 نسخة احتياطية",
    "menu.language": "🌐 اللغة / Language",
    "menu.welcome_title": "🤖 <b>لوحة تحكم بوابة الذكاء الاصطناعي</b>",
    "menu.welcome_body": (
        "أدر المزودين ومفاتيح API والنماذج والوصول إلى البوابة — كل ذلك من هنا."
    ),
    "menu.gateway_url": "🌐 رابط البوابة: {url}",
    "menu.your_id": "👤 معرّفك: {id}",
    "menu.pick_option": "اختر أحد الخيارات أدناه للبدء.",
    "menu.language_title": "🌐 <b>اللغة / Language</b>",
    "menu.language_body": "اختر لغة الواجهة لحسابك.",
    "menu.language_current": "اللغة الحالية: <b>{lang}</b>",
    "menu.lang_en": "🇬🇧 English",
    "menu.lang_ar": "🇸🇦 العربية",
    "menu.lang_switched_en": "✅ Language switched to English",
    "menu.lang_switched_ar": "✅ تم تغيير اللغة إلى العربية",

    # ── help ──────────────────────────────────────────────────
    "help.title": "📖 <b>كيف يعمل هذا البوت</b>",
    "help.step1": "<b>١. أضف مزودًا</b> — الاسم ورابط الأساس (مثل {example}).",
    "help.step2": "<b>٢. أضف مفاتيح API</b> — مفتاح في كل سطر، مع دعم اللصق الجماعي.",
    "help.step3": (
        "<b>٣. اختر وضع التوجيه</b> — تسلسلي (تبديل تلقائي عند الفشل) "
        "أو دوري (توزيع بالتساوي)."
    ),
    "help.step4": "<b>٤. أضف النماذج</b> — مثل {m1} و{m2}.",
    "help.step5": (
        "<b>٥. اختبر النموذج</b> — زر 🧪 يرسل طلبًا حقيقيًا ويعرض زمن الاستجابة."
    ),
    "help.step6": "<b>٦. أنشئ مفتاح بوابة</b> — يستخدمه العملاء عبر {auth}.",
    "help.client_example": "<b>مثال للعميل</b>",
    "help.fallback": (
        "🤔 لم أفهم هذه الرسالة.\n"
        "استخدم القائمة أدناه، أو أرسل /help للمساعدة."
    ),

    # ── buttons: providers ────────────────────────────────────
    "btn.add_provider": "➕ إضافة مزود",
    "btn.api_keys": "🔑 مفاتيح API",
    "btn.models": "🧠 النماذج",
    "btn.routing_mode": "🔀 وضع التوجيه",
    "btn.deactivate": "⏸ إيقاف مؤقت",
    "btn.activate": "▶️ تفعيل",
    "btn.proxies": "🌐 البروكسيات",
    "btn.edit_base_url": "✏️ تعديل رابط الأساس",
    "btn.proxy": "🌐 البروكسي",
    "btn.delete_provider": "🗑 حذف المزود",
    "btn.delete_yes": "🗑 نعم، احذف",
    "btn.provider_activated": "✅ تم تفعيل المزود",
    "btn.provider_deactivated": "⏸ تم إيقاف المزود",
    "btn.provider_deleted": "🗑 تم حذف المزود.",
    "btn.provider_already_gone": "⚠️ المزود لم يعد موجودًا.",
    "btn.base_url_updated": "✅ <b>تم تحديث رابط الأساس.</b>",
    "btn.proxy_updated": "✅ <b>تم تحديث البروكسي.</b>",
    "btn.routing_updated": "✅ <b>تم تحديث وضع التوجيه.</b>",
    "btn.mode_set": "الوضع: {mode}",

    # ── buttons: keys ─────────────────────────────────────────
    "btn.add_keys": "➕ إضافة مفاتيح",
    "btn.reset_failed": "♻️ إعادة تعيين المفاتيح الفاشلة",
    "btn.reset_status": "♻️ إعادة تعيين الحالة",
    "btn.delete_key": "🗑 حذف المفتاح",
    "btn.unbind_proxy": "🔓 فك ارتباط البروكسي",
    "btn.assign_proxy": "🔄 تعيين بروكسي متاح",
    "btn.key_deleted": "تم حذف المفتاح",
    "btn.key_reset": "تمت إعادة تعيين المفتاح",
    "btn.keys_reset": "تمت إعادة تعيين {count} مفتاح",

    # ── buttons: models ───────────────────────────────────────
    "btn.add_models": "➕ إضافة نماذج",
    "btn.test_model": "🧪 اختبار النموذج",
    "btn.test_again": "🧪 إعادة الاختبار",
    "btn.choose_another_proxy": "🔄 اختيار بروكسي آخر",
    "btn.model_disable": "⏸ تعطيل",
    "btn.model_enable": "▶️ تفعيل",
    "btn.delete": "🗑 حذف",
    "btn.model_enabled": "✅ تم تفعيل النموذج",
    "btn.model_disabled": "⏸ تم تعطيل النموذج",
    "btn.model_deleted": "تم حذف النموذج",

    # ── buttons: gateway keys ─────────────────────────────────
    "btn.generate_key": "➕ إنشاء مفتاح جديد",
    "btn.regenerate": "🔄 إعادة توليد",
    "btn.gateway_key_generated": "✅ تم إنشاء مفتاح البوابة",
    "btn.gateway_key_regenerated": "🔄 تم إعادة توليد المفتاح",
    "btn.enabled": "✅ مُفعَّل",
    "btn.disabled": "⏸ معطّل",
    "btn.gateway_key_deleted": "🗑 تم حذف مفتاح البوابة.",
    "btn.gateway_key_already_gone": "⚠️ المفتاح لم يعد موجودًا.",

    # ── buttons: admins ───────────────────────────────────────
    "btn.add_admin": "➕ إضافة معرّف مشرف",
    "btn.remove": "🗑 إزالة",
    "btn.refresh": "🔄 تحديث",
    "btn.refreshed": "تم التحديث",

    # ── buttons: proxies ──────────────────────────────────────
    "btn.add_proxies": "➕ إضافة بروكسيات (جماعي)",
    "btn.view_proxies": "📋 عرض البروكسيات",
    "btn.clear_unassigned": "🗑️ حذف غير المُخصَّصة",
    "btn.yes_clear": "🗑️ نعم، احذف غير المُخصَّصة",
    "btn.test_proxy": "🔌 اختبار البروكسي",
    "btn.unbind_from_key": "🔓 فك الارتباط عن المفتاح",
    "btn.delete_proxy": "🗑️ حذف البروكسي",
    "btn.proto_http": "🌐 http (افتراضي)",
    "btn.proto_socks5": "🧦 socks5",
    "btn.auto_assign": "⚡ تعيين البروكسيات تلقائيًا",
    "btn.unbind_all_provider": "🔓 فك ارتباط كل بروكسيات المزود",
    "btn.yes_unbind_all": "🔓 نعم، افكّ ارتباط الكل",
    "btn.prev": "◀️ السابق",
    "btn.next": "التالي ▶️",

    # ── titles ────────────────────────────────────────────────
    "title.providers": "🔌 <b>المزودون</b>",
    "title.providers_empty": (
        "🔌 <b>المزودون</b>\n{sep}\n"
        "لا يوجد مزودون بعد.\n\n"
        "اضغط <b>➕ إضافة مزود</b> لربط أول واجهة API."
    ),
    "title.providers_hint": "اضغط على مزود لإدارته.",
    "title.provider_created": "✅ <b>تم إنشاء المزود</b>",
    "title.provider_created_next": "التالي: أضف مفاتيح API والنماذج.",
    "title.keys": "🔑 <b>مفاتيح API — {provider}</b>",
    "title.keys_empty": (
        "🔑 <b>مفاتيح API — {provider}</b>\n{sep}\n"
        "لا توجد مفاتيح بعد. اضغط <b>➕ إضافة مفاتيح</b> وألصق مفتاحًا في كل سطر."
    ),
    "title.keys_hint": "اضغط على مفتاح لعرضه أو حذفه.",
    "title.keys_processed": "✅ <b>تمت معالجة المفاتيح</b>",
    "title.key_detail": "🔑 <b>المفتاح {key}</b>",
    "title.models": "🧠 <b>النماذج — {provider}</b>",
    "title.models_empty": (
        "🧠 <b>النماذج — {provider}</b>\n{sep}\n"
        "لا توجد نماذج بعد. اضغط <b>➕ إضافة نماذج</b> وألصق معرّف نموذج في كل سطر."
    ),
    "title.models_hint": "اضغط على نموذج لاختباره أو إدارته.",
    "title.models_processed": "✅ <b>تمت معالجة النماذج</b>",
    "title.test_ok": "🧪 <b>اختبار النموذج — نجاح</b>",
    "title.test_failed": "🧪 <b>اختبار النموذج — فشل</b>",
    "title.gateway_keys": "🔑 <b>مفاتيح البوابة الموحدة</b>",
    "title.gateway_keys_empty": (
        "🔑 <b>مفاتيح البوابة الموحدة</b>\n{sep}\n"
        "لا توجد مفاتيح بوابة بعد.\n\n"
        "اضغط <b>➕ إنشاء مفتاح جديد</b> لإنشاء مفتاح لعملائك."
    ),
    "title.gateway_keys_hint": "اضغط على مفتاح لعرضه أو إعادة توليده أو حذفه.",
    "title.gateway_key_detail": "🔑 <b>مفتاح البوابة #{id}</b>",
    "title.gateway_key_created": "✅ <b>تم إنشاء مفتاح البوابة</b>",
    "title.gateway_key_copy_now": (
        "⚠️ <b>انسخه الآن</b> — هذه الشاشة الوحيدة التي تعرض المفتاح كاملًا."
    ),
    "title.admins": "👮 <b>قائمة المشرفين</b>",
    "title.admins_hint": "هذه المعرّفات فقط هي التي يمكنها استخدام هذا البوت.",
    "title.dashboard": "📊 <b>لوحة المعلومات</b>",
    "title.dashboard_recent": "<b>أحدث الطلبات</b>",
    "title.gateway_info": "🌐 <b>معلومات البوابة</b>",
    "title.proxies_menu": "🌐 <b>مجمّع البروكسيات العام</b>",
    "title.proxies_list": "📋 <b>قائمة البروكسيات</b>",
    "title.proxies_list_empty": (
        "📋 <b>قائمة البروكسيات</b>\n{sep}\n"
        "لا توجد بروكسيات في المجمّع بعد.\n\n"
        "اضغط <b>➕ إضافة بروكسيات (جماعي)</b> وألصق الأسطر بصيغة {fmt}."
    ),
    "title.proxies_list_hint": "اضغط على بروكسي لاختباره أو فك ارتباطه أو حذفه.",
    "title.proxy_detail": "🌐 <b>البروكسي {endpoint}</b>",
    "title.proxy_add": "➕ <b>إضافة بروكسيات (جماعي)</b>",
    "title.proxy_import_done": "✅ <b>اكتمل استيراد البروكسيات</b>",
    "title.proxy_clear_confirm": "🗑️ <b>حذف البروكسيات غير المُخصَّصة؟</b>",
    "title.proxy_test_ok": "🔌 <b>اختبار البروكسي — متاح</b>",
    "title.proxy_test_failed": "🔌 <b>اختبار البروكسي — فشل</b>",
    "title.provider_proxies": "🌐 <b>البروكسيات — {provider}</b>",
    "title.auto_assign_done": "⚡ <b>اكتمل التعيين التلقائي</b>",
    "title.unbind_confirm": "🔓 <b>فك ارتباط كل بروكسيات المزود؟</b>",
    "title.unbind_done": "🔓 <b>تم تحرير البروكسيات</b>",
    "title.routing_mode": "🔀 <b>وضع التوجيه</b>",
    "title.edit_base_url": "✏️ <b>تعديل رابط الأساس</b>",
    "title.provider_proxy": "🌐 <b>بروكسي المزود</b>",
    "title.add_provider_1": "➕ <b>إضافة مزود — الخطوة ١/٢</b>",
    "title.add_provider_2": "➕ <b>إضافة مزود — الخطوة ٢/٢</b>",
    "title.add_keys": "🔑 <b>إضافة مفاتيح API</b>",
    "title.add_models": "🧠 <b>إضافة نماذج</b>",
    "title.add_admin": "👮 <b>إضافة مشرف</b>",
    "title.delete_provider_confirm": "🗑 <b>حذف المزود؟</b>",
    "title.backup": "📦 <b>نسخة احتياطية من قاعدة البيانات</b>",
    "title.backup_ready": "📦 <b>نسخة احتياطية</b> — {filename}",
    "title.backup_scheduled": "⏰ <b>نسخة احتياطية تلقائية</b>",

    # ── field labels ──────────────────────────────────────────
    "field.status": "الحالة: {value}",
    "field.base_url": "رابط الأساس: {value}",
    "field.api_path": "مسار API: {value}",
    "field.proxy": "البروكسي: {value}",
    "field.routing": "التوجيه: {value}",
    "field.keys": "🔑 المفاتيح: {total} إجمالًا (🟢 {active} · 🟡 {limited} · 🔴 {failed})",
    "field.proxies_coverage": "🌐 البروكسيات: {bound}/{total} مفتاح مرتبط",
    "field.models": "🧠 النماذج: {active}/{total} نشط",
    "field.created": "🕒 تاريخ الإنشاء: {value}",
    "field.rr_cursor": "🔄 مؤشر الدوري: {value}",
    "field.backup_time": "🕒 وقت النسخة: {value}",
    "field.backup_size": "📦 الحجم: {value}",
    "field.backup_stats": (
        "📊 قاعدة البيانات: {providers} مزود · {keys} مفتاح نشط · "
        "{models} نموذج · {proxies} بروكسي · {gateway_keys} مفتاح بوابة"
    ),
    "field.backup_interval": "⏰ الجدول: كل {hours} ساعة",
    "field.backup_status": "⚙️ النسخ التلقائي: {value}",
    "field.backup_last": "🕒 آخر نسخة: {value}",
    "field.name": "الاسم: {value}",
    "field.provider": "المزود: {value}",
    "field.label": "التسمية: {value}",
    "field.successes": "✅ النجاحات: {value}",
    "field.errors": "⚠️ الأخطاء: {value}",
    "field.consecutive_failures": "🔁 الإخفاقات المتتالية: {value}",
    "field.last_used": "🕒 آخر استخدام: {value}",
    "field.cooldown": "⏳ فترة الانتظار: {value} متبقية",
    "field.last_error": "❗ آخر خطأ: {value}",
    "field.added": "🕒 تاريخ الإضافة: {value}",
    "field.added_count": "المضاف: {value}",
    "field.duplicates_skipped": "المكرر المتخطى: {value}",
    "field.upstream_model": "معرّف النموذج لدى المزود: {value}",
    "field.requests": "📈 الطلبات: {value}",
    "field.last_test": "🧪 آخر اختبار: {value}",
    "field.last_test_never": "🧪 آخر اختبار: لم يُختبر بعد",
    "field.model": "النموذج: {value}",
    "field.http_status": "رمز HTTP: {value}",
    "field.key_used": "المفتاح المستخدم: {value}",
    "field.latency": "زمن الاستجابة: {value}",
    "field.response": "الرد: {value}",
    "field.error": "الخطأ: {value}",
    "field.cause": "السبب: {value}",
    "field.failure_detail": "• التفصيل: {value}",
    "cause.api_key": "🔑 مفتاح API",
    "cause.proxy": "🌐 البروكسي (وليس مفتاح API)",
    "cause.missing_keys": "🔑 مفاتيح مفقودة",
    "field.key": "المفتاح: {value}",
    "field.use_as": "استخدمه هكذا: {value}",
    "field.authorized_users": "المستخدمون المصرح لهم: {value}",
    "field.total_proxies": "إجمالي البروكسيات: {value}",
    "field.available_proxies": "🟢 متاح: {value}",
    "field.assigned_proxies": "🔗 مُخصَّص: {value}",
    "field.protocol": "البروتوكول: {value}",
    "field.endpoint": "نقطة الاتصال: {value}",
    "field.auth": "المصادقة: {value}",
    "field.username": "اسم المستخدم: {value}",
    "field.bound_key": "المفتاح المرتبط: {value}",
    "field.bound_at": "تاريخ الارتباط: {value}",
    "field.successful_requests": "✅ الطلبات الناجحة: {value}",
    "field.failed_requests": "⚠️ الطلبات الفاشلة: {value}",
    "field.last_check": "🔌 آخر فحص: {value}",
    "field.detail": "التفاصيل: {value}",
    "field.keys_in_provider": "المفاتيح في المزود: {value}",
    "field.keys_with_proxy": "مفاتيح لديها بروكسي: {value}",
    "field.keys_without_proxy": "مفاتيح بدون بروكسي: {value}",
    "field.global_pool": "<b>المجمّع العام</b>",
    "field.proxies_to_release": "البروكسيات المطلوب تحريرها: {value}",
    "field.released_to_pool": "المُعاد إلى المجمّع: {value}",
    "field.available_to_delete": "البروكسيات المتاحة للحذف: {value}",
    "field.assigned_kept": "البروكسيات المُخصَّصة المحفوظة: {value}",
    "field.page_info": "عرض الصفحة {page}/{pages} · {total} إجمالًا",
    "field.providers_active": "🔌 المزودون: {active}/{total} نشط",
    "field.keys_healthy": "🔑 مفاتيح المزودين: {healthy}/{total} سليم",
    "field.proxies_summary": "🌐 البروكسيات: {available} متاح · {assigned} مُخصَّص",
    "field.models_active": "🧠 النماذج: {value} نشط",
    "field.gateway_keys_count": "🗝 مفاتيح البوابة: {value}",
    "field.requests_served": "📈 الطلبات المخدومة: {value}",
    "field.failed_requests_total": "⚠️ الطلبات الفاشلة: {value}",
    "field.current": "الحالي: {value}",
    "field.current_language": "اللغة الحالية: <b>{value}</b>",

    # ── prompts ───────────────────────────────────────────────
    "prompt.provider_name": (
        "أرسل <b>اسم المزود</b> (تسمية قصيرة، مثل {example})."
    ),
    "prompt.provider_base_url": (
        "أرسل الآن <b>رابط الأساس</b>\nمثل {ex1} أو {ex2}"
    ),
    "prompt.new_base_url": "أرسل رابط الأساس الجديد:",
    "prompt.provider_proxy": (
        "أرسل رابط بروكسي ({http} أو {https} أو {socks})،\n"
        "أو أرسل {none} لتعطيل البروكسي."
    ),
    "prompt.add_keys": (
        "ألصق مفتاحًا في كل سطر (مع دعم اللصق الجماعي):\n{example}\n\n"
        "يتم تخطي المكرر تلقائيًا."
    ),
    "prompt.add_models": (
        "ألصق معرّف نموذج في كل سطر (مع دعم اللصق الجماعي):\n{example}\n\n"
        "هذه المعرّفات تصبح قيم {model} التي يرسلها عملاء البوابة."
    ),
    "prompt.add_admin": (
        "أرسل <b>معرّف مستخدم تيليجرام</b> للتصريح له (أرقام فقط).\n\n"
        "ملاحظة: يمكن للمستخدم معرفة معرّفه بمراسلة البوت — يظهر في رد "
        "رفض الوصول."
    ),
    "prompt.proxy_add": (
        "ألصق بروكسيًا في كل سطر. الصيغ المقبولة:\n\n{examples}\n\n"
        "الأسطر بدون بروتوكول تستخدم <b>{protocol}</b>.\n"
        "يتم تخطي المكرر والأسطر غير الصالحة تلقائيًا."
    ),
    "prompt.proxy_test_running": "🔌 جارٍ اختبار البروكسي…",

    # ── validations ───────────────────────────────────────────
    "valid.name_empty": "⚠️ لا يمكن أن يكون الاسم فارغًا. حاول مرة أخرى:",
    "valid.name_too_long": "⚠️ الاسم طويل جدًا (الحد 120 حرفًا). حاول مرة أخرى:",
    "valid.name_exists": "⚠️ يوجد مزود باسم {name} بالفعل.\nأرسل اسمًا مختلفًا:",
    "valid.url_invalid": "⚠️ {error}\nأرسل رابطًا صالحًا، مثل {example}",
    "valid.url_invalid_short": "⚠️ {error}\nأرسل رابطًا صالحًا:",
    "valid.no_keys": "⚠️ لم يتم العثور على مفاتيح. ألصق مفتاحًا واحدًا على الأقل:",
    "valid.no_models": "⚠️ لم يتم العثور على معرّفات نماذج. ألصق واحدًا على الأقل:",
    "valid.no_proxies": "⚠️ لم يتم العثور على أسطر بروكسي. ألصق بروكسيًا واحدًا على الأقل:",
    "valid.admin_not_numeric": "⚠️ هذا ليس معرّف تيليجرام رقميًا. أرسل أرقامًا فقط:",

    # ── alerts ────────────────────────────────────────────────
    "alert.no_proxies_bound": "لا توجد بروكسيات مرتبطة بهذا المزود.",
    "alert.no_available_proxies": "لا توجد بروكسيات متاحة في المجمّع. أضف بعضها من 🌐 البروكسيات.",
    "alert.no_unassigned_proxies": "لا توجد بروكسيات غير مُخصَّصة للحذف.",
    "alert.bound_count": "تم ربط {count}",
    "alert.released_count": "تم تحرير {count}",
    "alert.assigned_ok": "✅ تم التعيين",
    "alert.not_assigned": "لم يتم التعيين",
    "alert.unbound": "تم فك الارتباط",
    "alert.already_free": "متاح بالفعل",
    "alert.no_proxy_bound": "لا يوجد بروكسي مرتبط",
    "alert.proto_http": "البروتوكول الافتراضي: http",
    "alert.proto_socks5": "البروتوكول الافتراضي: socks5",
    "alert.cancelled": "تم الإلغاء",
    "alert.removed_count": "تمت إزالة {count}",

    # ── prose blocks ──────────────────────────────────────────
    "text.delete_provider_confirm": (
        "سيؤدي هذا إلى حذف {keys} مفتاح و{models} نموذج نهائيًا."
    ),
    "text.strategy_help": (
        "<b>1️⃣ تسلسلي (تبديل تلقائي عند الفشل)</b>\n"
        "يثبّت كل الطلبات على مفتاح أساسي واحد؛ وعند الفشل "
        "(401/403/429/5xx/انتهاء المهلة) يُعتبر غير سليم ويتولى "
        "المفتاح السليم التالي.\n\n"
        "<b>2️⃣ دوري (توزيع بالتساوي)</b>\n"
        "يوزّع الطلبات بالتساوي على كل المفاتيح السليمة بالتناوب."
    ),
    "text.proxies_menu_body": (
        "تعيش البروكسيات في مجمّع مشترك مستقل عن المزودين. "
        "كل بروكسي يُربط <b>بشكل دائم 1:1</b> بمفتاح API واحد — "
        "ولا يتغيّر أبدًا بين الطلبات."
    ),
    "text.proxies_menu_hint": (
        "استخدم <b>⚡ تعيين البروكسيات تلقائيًا</b> داخل المزود لربط مفاتيحه."
    ),
    "text.provider_proxies_help": (
        "<b>⚡ تعيين البروكسيات تلقائيًا</b> يربط كل مفتاح بدون بروكسي "
        "ببروكسي متاح واحد (1:1، دائم). لا يتم استبدال الارتباطات الحالية أبدًا."
    ),
    "text.provider_unbind_help": (
        "<b>🔓 فك ارتباط الكل</b> يحرّر كل بروكسي مرتبط بمفاتيح هذا المزود "
        "ويعيده إلى المجمّع العام."
    ),
    "text.proxy_clear_warning": (
        "لا يمكن التراجع عن هذا الإجراء. البروكسيات المُخصَّصة لا تُمسّ أبدًا."
    ),
    "text.proxy_unbind_warning": (
        "تعود البروكسيات المحرَّرة إلى المجمّع العام بحالة 🟢 متاح "
        "ويمكن إعادة تعيينها لاحقًا."
    ),
    "text.proxy_bound_to_key": "مرتبط بالمفتاح {key}",
    "text.proxy_available_line": "متاح · {protocol}",
    "text.proxy_auth_user_pass": "🔐 مستخدم + كلمة مرور",
    "text.proxy_auth_none": "— بدون —",
    "text.proxy_sticky": "<b>ثابت 1:1</b>",
    "text.proxy_inline_override": "(تجاوز مضمّن)",
    "text.proxy_none_direct": "— بدون (اتصال مباشر) —",
    "text.proxy_reachable": "✅ يمكن الوصول إليه",
    "text.proxy_unreachable": "❌ لا يمكن الوصول إليه",
    "text.proxy_rejected_lines": "<b>الأسطر المرفوضة</b>",
    "text.proxy_more_invalid": "… و{count} أخرى",
    "text.proxy_import_summary": (
        "المضاف: <b>{added}</b> | المكرر المتخطى: <b>{duplicates}</b> "
        "| غير الصالح: <b>{invalid}</b>"
    ),
    "text.auto_assign_bound": "✅ تم ربط <b>{bound}</b> بروكسي بـ <b>{bound}</b> مفتاح.",
    "text.auto_assign_missing": "⚠️ ما زال <b>{missing}</b> مفتاح بحاجة إلى بروكسي.",
    "text.auto_assign_pool_empty": (
        "لم يبقَ في المجمّع العام أي بروكسي متاح — "
        "أضف المزيد من <b>🌐 البروكسيات → ➕ إضافة بروكسيات</b>."
    ),
    "text.proxy_unbound_msg": "🔓 تم فك ارتباط البروكسي وإعادته إلى المجمّع.",
    "text.proxy_no_proxy_msg": "⚠️ لم يكن لهذا المفتاح بروكسي.",
    "text.proxy_released_msg": "🔓 تم تحرير البروكسي وإعادته إلى المجمّع.",
    "text.proxy_already_free_msg": "⚠️ كان البروكسي متاحًا بالفعل.",
    "text.proxy_deleted_msg": "🗑 تم حذف البروكسي.",
    "text.proxy_cleared_msg": "🗑 تم حذف <b>{count}</b> بروكسي غير مُخصَّص.",
    "text.key_reset_msg": "♻️ <b>تمت إعادة تعيين المفتاح إلى 🟢 نشط.</b>",
    "text.keys_reset_msg": "♻️ <b>تمت إعادة تعيين {count} مفتاح إلى 🟢 نشط.</b>",
    "text.testing_model": "🧪 <b>جارٍ اختبار {model}…</b>",
    "text.testing_prompt": "الإرسال: {prompt}",
    "text.key_deleted_msg": "🗑 تم حذف المفتاح.",
    "text.model_deleted_msg": "🗑 تم حذف النموذج.",
    "text.admin_removed_msg": "🗑 تمت إزالة <b>{id}</b> من القائمة البيضاء.",
    "text.admin_added_msg": "✅ تمت إضافة <b>{id}</b> إلى القائمة البيضاء.",
    "text.admin_already_gone": "⚠️ المشرف لم يعد موجودًا.",
    "text.gateway_endpoints": "<b>نقاط النهاية</b>",
    "text.gateway_endpoint_chat": "• {ep} — رد JSON أو بث SSE",
    "text.gateway_endpoint_models": "• {ep} — النماذج النشطة",
    "text.gateway_endpoint_health": "• {ep} — فحص الحالة",
    "text.gateway_auth": "<b>المصادقة</b>",
    "text.gateway_streaming": "<b>البث</b>",
    "text.gateway_streaming_body": "أضف {code} إلى جسم الطلب.",
    "text.gateway_failover": "<b>التبديل عند الفشل</b>",
    "text.gateway_failover_body": (
        "حتى {attempts} محاولة مفتاح لكل طلب؛ "
        "المفاتيح الفاشلة تدخل فترة انتظار تلقائيًا."
    ),
    "text.role_super_admin": "👑 مشرف عام",
    "text.role_admin": "👤 مشرف",
    "text.test_verdict_ok": "✅ نجح",
    "text.test_verdict_failed": "❌ فشل",
    "text.test_failed_mark": " · 🧪 فشل",
    "title.proxy_picker": "🌐 <b>اختيار بروكسي بديل</b>",
    "title.proxy_verifying": "⏳ <b>جارٍ التحقق من البروكسي قبل الربط</b>",
    "title.proxy_verify_failed": "❌ <b>فشل التحقق من البروكسي</b>",
    "text.key_recovery_hint": (
        "🤖 المراقبة الخلفية: سيتم إعادة فحص هذا المفتاح تلقائيًا بعد انتهاء "
        "فترة الانتظار وتنشيطه فور نجاحه."
    ),
    "text.proxy_failure_hint": (
        "🌐 المشكلة في البروكسي المرتبط — وليست في مفتاح API. "
        "اختر بروكسيًا بديلًا من الأسفل وسيتم التحقق منه قبل ربطه."
    ),
    "text.proxy_picker_hint": (
        "اضغط على بروكسي من الأسفل. سيتم التحقق منه بطلب حقيقي للنموذج "
        "قبل ربطه بالمفتاح، ثم تُعاد تجربة النموذج تلقائيًا."
    ),
    "text.proxy_picker_empty": (
        "لا توجد بروكسيات متاحة وسليمة. أضف بروكسيات شغالة للمجمّع "
        "(أو اختبر/أصلح الفاشلة) أولًا."
    ),
    "text.proxy_verify_running": (
        "1) فحص نفق البروكسي  2) طلب حقيقي للمزود عبره  "
        "3) الربط وإعادة اختبار النموذج. انتظر قليلًا…"
    ),
    "text.proxy_verify_stage_tunnel": "فحص نفق البروكسي",
    "text.proxy_verify_stage_provider": "طلب المزود عبر البروكسي",
    "text.proxy_rebound_msg": "✅ تم التحقق من البروكسي {proxy} وربطه بالمفتاح {key}.",
    "field.current_proxy": "البروكسي الحالي (فاشل): {value}",
    "field.healthy_candidates": "✅ بروكسيات متاحة وسليمة: {value}",
    "field.skipped_proxies": "⚠️ بروكسيات فاشلة تم تخطيها: {value}",
    "field.stage": "المرحلة: {value}",
    "prompt.proxy_verify_running": "⏳ جارٍ التحقق من البروكسي…",
    "text.key_success_errors": "   ✅ {ok} · ⚠️ {err}",
    "text.key_cooldown_suffix": " · ⏳ انتظار {value}",
    "text.model_counters": "   📈 {req} طلب · ⚠️ {err}{extra}",
    "text.gateway_key_counters": "   📈 {req} طلب · ⚠️ {err} · 🕒 {used}",
    "text.recent_request_line": "{mark} {stream} {model} · {status} · {latency}",
    "text.provider_line": "   🔗 {url}",
    "text.provider_line2": (
        "   🔑 {healthy}/{total} مفتاح سليم · 🧠 {models} نموذج · 🔀 {strategy}"
    ),
    "text.admin_denied": (
        "🚫 <b>تم رفض الوصول.</b>\n\n"
        "غير مصرّح لك باستخدام هذا البوت.\n"
        "معرّف تيليجرام الخاص بك: {id}"
    ),
    "text.admin_denied_alert": "🚫 تم رفض الوصول.",

    # ── backup ────────────────────────────────────────────────
    "text.backup_intro": (
        "نسخة متسقة من قاعدة بيانات SQLite، مأخوذة عبر واجهة النسخ الاحتياطي "
        "المباشر أثناء عمل البوابة."
    ),
    "text.backup_delivered": (
        "تم إرسال نسخة قاعدة البيانات إليك كملف، وحُذفت النسخة المؤقتة من الخادم."
    ),
    "text.backup_scheduled": "تُرسل نسخة احتياطية تلقائية إلى المشرف الأعلى كل {hours} ساعة.",
    "text.backup_disabled": "النسخ الاحتياطي التلقائي معطّل (BACKUP_ENABLED=false).",
    "text.backup_manual_hint": "اضغط 📦 نسخة احتياطية في أي وقت لإنشاء نسخة جديدة.",
    "text.backup_failed": (
        "❌ <b>فشل النسخ الاحتياطي.</b>\n{error}\n\nلم تُلمس قاعدة البيانات."
    ),
    "text.backup_caption": (
        "📦 <b>نسخة احتياطية من قاعدة البيانات</b>\n"
        "🕒 وقت النسخة: {time}\n"
        "📦 الحجم: {size}\n"
        "📊 قاعدة البيانات: {providers} مزود · {keys} مفتاح نشط · "
        "{models} نموذج · {proxies} بروكسي · {gateway_keys} مفتاح بوابة"
    ),
    "text.backup_caption_scheduled": "⏰ <b>نسخة احتياطية تلقائية</b>",
    "text.backup_caption_manual": "👤 <b>نسخة احتياطية يدوية</b>",
    "alert.backup_sent": "📦 تم إرسال النسخة الاحتياطية",
    "alert.backup_failed": "❌ فشل النسخ الاحتياطي",
    "alert.backup_working": "⏳ جاري إنشاء النسخة…",

    # ── units / misc ──────────────────────────────────────────
    "unit.ms": "{value} مللي ثانية",
    "unit.req": "{value} طلب",
    "misc.unknown": "—",
    "misc.unknown_error": "خطأ غير معروف",
    "misc.http": "HTTP {code}",
    "misc.protocol_none": "— بدون —",
    "misc.language_en": "الإنجليزية",
    "misc.language_ar": "العربية",
}
