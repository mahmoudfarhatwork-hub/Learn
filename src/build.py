"""Build the single-file NyxLearn web application from maintained source content."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = ROOT / "src" / "content"
APP_TEMPLATE = ROOT / "src" / "app.html"
OUTPUT_FILE = ROOT / "web" / "index.html"

LAB_IDS = {
    "csrf",
    "cors",
    "mass",
    "idor",
    "sqli",
    "xss",
    "path",
    "ssrf",
    "jwt",
    "logic",
    "race",
    "report",
}


def load_assignment(filename: str, marker: str) -> Any:
    """Extract JSON assigned to a known JavaScript variable in a course file."""
    path = CONTENT_DIR / filename
    source = path.read_text(encoding="utf-8")
    marker_position = source.find(marker)
    if marker_position < 0:
        raise ValueError(f"{filename}: expected marker {marker!r} was not found")

    json_start = marker_position + len(marker)
    try:
        parsed, _ = json.JSONDecoder().raw_decode(source[json_start:].lstrip())
    except json.JSONDecodeError as exc:
        raise ValueError(f"{filename}: invalid course JSON: {exc}") from exc
    return parsed


def course(filename: str, track: str) -> list[dict[str, Any]]:
    """Normalize a course whose lessons use the shared COURSE structure."""
    lessons = load_assignment(filename, "const COURSE=").get("lessons")
    if not isinstance(lessons, list):
        raise ValueError(f"{filename}: COURSE.lessons must be a list")

    result: list[dict[str, Any]] = []
    for number, lesson in enumerate(lessons):
        question = lesson["q"]
        result.append(
            {
                "id": f"{track}{number}",
                "track": track,
                "title": lesson["title"],
                "goal": lesson.get("goal"),
                "body": lesson["body"],
                "code": lesson.get("code"),
                "tasks": lesson["tasks"],
                "quiz": [[question["text"], question["options"], question["a"], question["why"]]],
            }
        )
    return result


def load_python_course() -> list[dict[str, Any]]:
    """Load every numbered Python course part in order and validate its IDs."""
    numbered_parts: list[tuple[int, Path]] = []
    for path in CONTENT_DIR.glob("Python_Interactive_Course_Part*.html"):
        suffix = path.stem.rpartition("Part")[2]
        if not suffix.isdigit():
            raise ValueError(f"{path.name}: expected a numeric Part suffix")
        numbered_parts.append((int(suffix), path))

    if not numbered_parts:
        raise FileNotFoundError(
            f"No Python course parts were found in {CONTENT_DIR}"
        )

    numbered_parts.sort(key=lambda item: item[0])
    lessons: list[dict[str, Any]] = []
    for expected_part, (actual_part, path) in enumerate(numbered_parts, start=1):
        if actual_part != expected_part:
            raise ValueError(
                f"{path.name}: expected Python course part {expected_part:02d}; "
                "part numbering must be continuous"
            )

        part_lessons = load_assignment(path.name, "const lessons =")
        if not isinstance(part_lessons, list):
            raise ValueError(f"{path.name}: lessons must be a list")
        for lesson in part_lessons:
            if not isinstance(lesson, dict) or type(lesson.get("id")) is not int:
                raise ValueError(f"{path.name}: every lesson needs an integer id")
        lessons.extend(part_lessons)

    lesson_ids = [lesson["id"] for lesson in lessons]
    if lesson_ids != list(range(1, len(lessons) + 1)):
        raise ValueError("Python lesson IDs must be unique and continuous from 1")

    return lessons


def lab(identifier: str, title: str) -> dict[str, Any]:
    return {"id": f"lab_{identifier}", "track": "لاب", "title": title, "lab": identifier}


def extra(
    identifier: str,
    title: str,
    body: list[str],
    question: str,
    options: list[str],
    explanation: str,
) -> dict[str, Any]:
    return {
        "id": identifier,
        "track": "أمن الويب",
        "title": title,
        "body": body,
        "tasks": ["لخّص الدرس بكلامك في ملف ملاحظات."],
        "quiz": [[question, options, 0, explanation]],
    }


def gate(identifier: str, title: str, tasks: list[str]) -> dict[str, Any]:
    return {
        "id": identifier,
        "track": "الجاهزية للميدان",
        "title": title,
        "body": ["المرحلة دي خارج المحاكاة. علّم المهمة بعد ما تنفذها فعلًا."],
        "tasks": tasks,
        "quiz": [
            [
                "لقيت ثغرة فيها بيانات مستخدمين حقيقيين. تعمل إيه؟",
                ["أتوقف عند أقل إثبات وأبلغ", "أنزّل البيانات كلها كدليل"],
                0,
                "أقل إثبات ممكن، ثم بلّغ.",
            ]
        ],
    }



TRACK_ASSESSMENTS = {
    "linux": {
        "track": "Linux",
        "title": "اختبار مواقف Linux",
        "body": [
            "اقرأ الموقف وحدد أمر التشخيص أو الإجراء الأنسب قبل تغيير حالة النظام.",
            "الأسئلة تقيس اختيار الأداة المناسبة وفهم نتيجة الأمر، لا حفظ أسماء الأوامر فقط.",
        ],
        "tasks": [
            "اكتب خطة تشخيص لخدمة متوقفة ومساحة قرص منخفضة، ووضّح متى تستخدم df ومتى تستخدم du.",
        ],
        "quiz": [
            [
                "خدمة تعمل عبر systemd فشلت في البدء. تريد معرفة الحالة والسبب قبل إجراء أي تغيير. ما البداية الأنسب؟",
                ["إعادة تشغيل الجهاز فورًا", "فحص حالة الوحدة ثم مراجعة سجلها", "حذف ملفات السجل", "منح الجميع صلاحيات كاملة"],
                1,
                "ابدأ بالملاحظة: افحص حالة الخدمة ثم اقرأ سجلها؛ لا تغيّر النظام قبل معرفة سبب الفشل.",
            ],
            [
                "تريد معرفة هل نظام الملفات الذي يحتوي /var امتلأ، لا معرفة أكبر مجلد داخله. ما الأداة الأنسب أولًا؟",
                ["df -h", "du -sh /var/*", "whoami", "chmod"],
                0,
                "df يعرض استخدام أنظمة الملفات؛ du يساعد في تحديد استهلاك مجلد أو مسار.",
            ],
            [
                "ملف سكربت يجب أن يكون للمالك قراءة وكتابة وتنفيذ، وللمجموعة قراءة وتنفيذ، ولا صلاحيات للآخرين. ما النمط المناسب؟",
                ["777", "644", "750", "600"],
                2,
                "750 تعني 7 للمالك و5 للمجموعة و0 للآخرين.",
            ],
        ],
    },
    "bash": {
        "track": "Bash",
        "title": "اختبار مواقف Bash",
        "body": [
            "هذه مواقف من سكربتات يومية: مسارات غير بسيطة، أخطاء في الأنابيب، وتمرير معاملات.",
            "اختر سلوكًا صريحًا وآمنًا بدل الاعتماد على نجاح ظاهري.",
        ],
        "tasks": [
            "اكتب سكربتًا تجريبيًا يتعامل مع مسار يحتوي مسافات، ويتحقق من فشل إحدى مراحل pipeline.",
        ],
        "quiz": [
            [
                "يقرأ سكربت اسم ملف من متغير، وقد يحتوي الاسم على مسافات. أي استخدام يحافظ على المسار كوسيط واحد؟",
                ["cat $file", "cat \"$file\"", "eval \"$file\"", "for file in $file"],
                1,
                "اقتباس المتغير يمنع تقسيم المسار إلى عدة وسائط بسبب المسافات أو محارف التوسعة.",
            ],
            [
                "لديك pipeline من أكثر من أمر. قد يفشل الأمر الأول بينما ينجح الأخير، وتريد أن يعكس رمز الخروج فشل أي مرحلة. ما الإعداد المناسب؟",
                ["set -o pipefail", "إضافة ; في النهاية", "استخدام echo بدلًا من الأوامر", "تجاهل رمز الخروج"],
                0,
                "pipefail يجعل نتيجة pipeline تعكس فشل أمر ضمن السلسلة بدل الاكتفاء برمز آخر أمر.",
            ],
            [
                "دالة Bash تستقبل مسارًا كأول وسيط. كيف تصل إلى الوسيط الأول داخل الدالة؟",
                ["$0", "$@", "$1", "$#"],
                2,
                "$1 هو الوسيط الأول؛ $@ يمثل جميع الوسائط و$# عددها.",
            ],
        ],
    },
    "html": {
        "track": "HTML",
        "title": "اختبار مواقف HTML",
        "body": [
            "قيّم بنية الصفحة من زاوية الدلالة وإتاحة الوصول والتحقق من المدخلات.",
            "الاختيار الصحيح يجب أن يخدم المستخدم والتقنيات المساعدة، لا المظهر وحده.",
        ],
        "tasks": [
            "أنشئ نموذجًا صغيرًا وجدول بيانات، ثم افحص ارتباط labels وتسلسل العناوين باستخدام لوحة المفاتيح.",
        ],
        "quiz": [
            [
                "نموذج تسجيل يعرض حقل بريد إلكتروني. تريد أن يعلن قارئ الشاشة اسم الحقل وأن يعمل النقر على التسمية للانتقال إليه. ما المطلوب؟",
                ["وضع النص بجوار input فقط", "ربط label عبر for مع id مطابق", "استخدام placeholder بدل label", "إخفاء التسمية بلون الخلفية"],
                1,
                "يجب ربط label بالحقل بواسطة for وid؛ placeholder ليس بديلًا موثوقًا عن التسمية.",
            ],
            [
                "صفحة تعرض درجات الطلاب في صفوف وأعمدة. ما البنية الأكثر ملاءمة للبيانات؟",
                ["استخدام div متداخلة بلا دلالة", "استخدام جدول مع caption وth ذات scope", "استخدام صورة للجدول", "استخدام عناصر h1 لكل خلية"],
                1,
                "الجدول الدلالي مع caption ورؤوس موصوفة يجعل العلاقات بين الصفوف والأعمدة مفهومة.",
            ],
            [
                "تحتوي الصفحة على أيقونة زخرفية لا تضيف معلومة أو وظيفة. ما النص البديل الأنسب؟",
                ["alt=\"\" ", "alt=\"صورة\"", "حذف كل سمات img", "كتابة وصف طويل غير مرتبط"],
                0,
                "الصورة الزخرفية تستخدم نصًا بديلًا فارغًا حتى لا يعلن قارئ الشاشة محتوى غير مفيد.",
            ],
        ],
    },
    "css": {
            "track": "CSS",
            "title": "اختبار مواقف CSS",
            "body": [
                    "قيّم اختيارك للتخطيط المتجاوب وإتاحة الوصول باستخدام مواقف تصميم حقيقية.",
                    "اختر حلًا يحافظ على المحتوى ويعمل مع الشاشات ولوحة المفاتيح."
            ],
            "tasks": [
                    "أنشئ صفحة بطاقات باستخدام Grid تتجاوب مع العرض، وأضف حالة تركيز واضحة واختبار reduced-motion."
            ],
            "quiz": [
                    [
                            "شبكة بطاقات تسبب تمريرًا أفقيًا على شاشة صغيرة. تريد أن يصبح كل كارت بعرض الحاوية ثم تتعدد الأعمدة عند اتساع المساحة. أي نهج مناسب؟",
                            [
                                    "تثبيت عرض كل بطاقة على 600px",
                                    "استخدام Grid مع أعمدة مرنة وmedia query أو auto-fit/minmax",
                                    "إخفاء البطاقات الزائدة",
                                    "استخدام position:absolute لكل بطاقة"
                            ],
                            1,
                            "الأعمدة المرنة وminmax أو media queries تسمح بتغيير عدد الأعمدة دون إخفاء المحتوى."
                    ],
                    [
                            "أزل مطور outline من كل الأزرار، وأصبح مستخدم لوحة المفاتيح لا يعرف أي زر عليه التركيز. ما الإصلاح الأفضل؟",
                            [
                                    "الإبقاء على الإزالة لأن النقر يعمل",
                                    "إضافة :focus-visible بمؤشر واضح",
                                    "تغيير لون الخلفية عند hover فقط",
                                    "جعل الأزرار غير قابلة للتركيز"
                            ],
                            1,
                            ":focus-visible يوفر مؤشر تركيز مرئيًا عند الحاجة، خاصةً أثناء التنقل بلوحة المفاتيح."
                    ],
                    [
                            "صفحة تستخدم ثلاثة أعمدة على سطح المكتب لكنها مزدحمة على الهاتف. أي ترتيب يحافظ على تجربة mobile-first؟",
                            [
                                    "ثلاثة أعمدة دائمًا",
                                    "عمود واحد افتراضيًا ثم توسيع التخطيط داخل media query",
                                    "تصغير كل النصوص إلى 8px",
                                    "إخفاء العمود الأوسط"
                            ],
                            1,
                            "ابدأ بتخطيط عمود واحد، ثم زد الأعمدة عندما تسمح مساحة العرض بذلك."
                    ]
            ]
    },
    "javascript": {
        "track": "JavaScript",
        "title": "اختبار مواقف JavaScript",
        "body": [
            "ستتعامل مع مدخلات غير موثوقة وطلبات HTTP غير ناجحة وتحديث واجهة المستخدم.",
            "فرّق بين نجاح الاتصال ونجاح استجابة HTTP، وبين النص وHTML.",
        ],
        "tasks": [
            "اكتب مثالًا يعرض نص مستخدم باستخدام API آمن، ويتعامل صراحةً مع استجابة HTTP غير ناجحة.",
        ],
        "quiz": [
            [
                "تستقبل صفحة تعليقًا كتبه مستخدم وتريد عرضه كنص عادي، لا تفسيره كعناصر HTML. أي API تختار؟",
                ["innerHTML", "eval", "textContent", "document.write"],
                2,
                "textContent يعرض المدخل كنص؛ لا تحوّله إلى HTML قابل للتفسير.",
            ],
            [
                "طلب fetch إلى مسار غير موجود أعاد استجابة HTTP 404. لماذا دخل التنفيذ إلى then بدل catch؟",
                ["fetch يرفض كل استجابات 4xx", "fetch ينجح على مستوى الشبكة؛ افحص response.ok لمعرفة نجاح HTTP", "404 تعني أن JSON صحيح", "catch لا يعمل في المتصفح"],
                1,
                "fetch يرفض عادةً أخطاء الشبكة، لكنه لا يرفض تلقائيًا استجابات 404 أو 500؛ افحص response.ok.",
            ],
            [
                "تحتاج قراءة JSON بعد جلب البيانات، مع التأكد أولًا من أن الاستجابة ناجحة. ما الترتيب الأنسب؟",
                ["استدعاء response.json ثم تجاهل status", "فحص response.ok ثم انتظار response.json", "استخدام eval على response.text", "تخزين Response كأنه كائن بيانات"],
                1,
                "تحقق من response.ok أولًا، ثم استخدم await response.json() لتحليل الجسم.",
            ],
        ],
    },
    "python": {
        "track": "Python",
        "title": "اختبار مواقف Python",
        "body": [
            "الأسئلة تربط المكتبات والملفات وقواعد البيانات بسلوك برنامج قابل للصيانة.",
            "انتبه إلى المهلة الزمنية، والاستثناءات، وتكرار تشغيل البرنامج.",
        ],
        "tasks": [
            "اكتب مثالًا يقرأ JSON من ملف، ويجري طلب HTTP بمهلة محددة، ويحفظ سجلًا في SQLite دون تكراره.",
        ],
        "quiz": [
            [
                "برنامج يستخدم requests لجلب بيانات من API. بعض الطلبات تتوقف طويلًا وبعض الردود تحمل status مثل 500. ما المعالجة الأفضل؟",
                ["ترك الطلب بلا timeout وتجاهل status", "تحديد timeout وفحص status عبر raise_for_status", "تحويل الرد إلى str فقط", "إعادة تشغيل الجهاز عند كل خطأ"],
                1,
                "حدد timeout، ثم تعامل مع status غير الناجح صراحةً قبل استخدام البيانات.",
            ],
            [
                "برنامج يستورد json ويقرأ ملفًا مفتوحًا بالفعل باسم file_obj. أي دالة تقرأ كائن JSON من الملف؟",
                ["json.dumps(file_obj)", "json.loads(file_obj)", "json.load(file_obj)", "json.encode(file_obj)"],
                2,
                "json.load تقرأ من كائن ملف؛ json.loads تقرأ من نص.",
            ],
            [
                "تُشغّل أداة الاستيراد مرتين، فتتكرر السجلات في SQLite. ما التصميم الذي يعالج التكرار على مستوى قاعدة البيانات؟",
                ["تكوين مفتاح فريد واستخدام INSERT بمعاملات وسياسة تعارض واضحة", "إزالة قاعدة البيانات عند كل تشغيل", "تركيب القيم داخل SQL كنص", "الاعتماد على أن المستخدم لن يعيد التشغيل"],
                0,
                "استخدم مفتاحًا فريدًا ومعاملات SQL، وحدد سلوك التعارض مثل تجاهل السجل أو تحديثه.",
            ],
        ],
    },
    "c": {
        "track": "C",
        "title": "اختبار مواقف C",
        "body": [
            "هذه مواقف تتطلب احترام حدود المصفوفات وعمر الذاكرة وحدود المخازن.",
            "اختر حلًا يوضح حجم الذاكرة والتحقق من نتيجة الحجز.",
        ],
        "tasks": [
            "اكتب حلقة تمر على مصفوفة من n عناصر، ثم مثالًا يحجز ذاكرة ديناميكية ويتحقق منها ويحررها.",
        ],
        "quiz": [
            [
                "مصفوفة C تحتوي 5 عناصر، وتستخدم حلقة لزيارة كل عنصر. أي شرط يمنع الوصول إلى فهرس خارج حدودها؟",
                ["i <= 5", "i < 5", "i < 6", "i = 5"],
                1,
                "الفهارس الصالحة هي من 0 إلى 4؛ لذلك يتوقف الشرط عند i < 5.",
            ],
            [
                "حجزت مصفوفة ديناميكية من n عناصر int. أي ممارسة صحيحة بعد malloc؟",
                ["استخدام المؤشر مباشرة دون فحص", "فحص المؤشر لاحتمال NULL ثم تحريره مرة واحدة عند الانتهاء", "تحرير كل عنصر منفردًا رغم أنها كتلة واحدة", "استخدام sizeof على قيمة ثابتة لا علاقة لها بالنوع"],
                1,
                "تحقق من نجاح الحجز، واحتفظ بمالك واضح للكتلة، ثم استدع free مرة واحدة.",
            ],
            [
                "تريد نسخ نص إلى مخزن حجمه معروف. ما الخيار الذي يساعد على تقييد عدد البايتات المكتوبة؟",
                ["gets", "strcpy دون فحص", "snprintf مع حجم المخزن", "إضافة \\0 بعد نهاية المخزن"],
                2,
                "snprintf تستقبل حجم المخزن؛ افحص قيمة الإرجاع لمعرفة ما إذا كان النص قد اقتُطع.",
            ],
        ],
    },
    "tools": {
        "track": "الأدوات",
        "title": "اختبار مواقف أدوات الأمن",
        "body": [
            "اختيار الأداة يأتي بعد تحديد التصريح والنطاق والهدف من جمع الدليل.",
            "نتيجة الأداة مؤشر يحتاج مراجعة، وليست حكمًا نهائيًا على وجود ثغرة.",
        ],
        "tasks": [
            "في مختبر محلي مصرح به، وثّق الهدف من كل أداة وما الذي تثبته مخرجاتها وما لا تثبته.",
        ],
        "quiz": [
            [
                "وصلتك مهمة اختبار، لكن وصف البرنامج لا يذكر النطاق المسموح بوضوح. ماذا تفعل قبل تشغيل أي أداة؟",
                ["تجربة الأصول القريبة حتى يظهر رد", "قراءة السياسة وطلب توضيح مكتوب للنطاق والتصريح", "تشغيل فحص نشط بأعلى سرعة", "استخدام حساب شخص آخر"],
                1,
                "لا تبدأ الفحص قبل وضوح الأصول المصرح بها والقيود؛ الغموض ليس تصريحًا.",
            ],
            [
                "في Wireshark تريد إخفاء بعض الحزم من العرض مؤقتًا دون تغيير ملف الالتقاط نفسه. ما الذي تستخدمه؟",
                ["Display Filter", "حذف الحزم من الملف", "إعادة تشغيل واجهة الشبكة", "تغيير عنوان IP"],
                0,
                "مرشح العرض يحدد ما تراه على الشاشة ولا يحذف الحزم من ملف الالتقاط.",
            ],
            [
                "اكتشفت أداة فحص سرًا/رمز وصول داخل مستودع. ما أول استجابة مناسبة؟",
                ["نسخه إلى تقرير عام", "تركه لأن المستودع خاص", "إلغاء الرمز أو تدويره ثم مراجعة نطاق التعرض", "إرساله في رسالة غير مشفرة"],
                2,
                "اعتبر الرمز مكشوفًا: أبطله أو دوّره أولًا، ثم افحص مكان استخدامه وسجلات التعرض.",
            ],
        ],
    },
    "vulnerabilities": {
        "track": "الثغرات",
        "title": "اختبار مواقف أمن التطبيقات",
        "body": [
            "اختبر قدرة تصميم الضوابط الدفاعية في الخادم والتعامل الآمن مع البيانات.",
            "هذه أسئلة مفاهيمية دفاعية؛ طبّقها فقط على تطبيقات تملكها أو مختبرات مصرح بها.",
        ],
        "tasks": [
            "ارسم تدفقًا يوضح أين يتحقق الخادم من ملكية المورد، وكيف يفصل SQL بين الاستعلام والبيانات.",
        ],
        "quiz": [
            [
                "واجهة التطبيق تخفي زر تعديل بيانات مستخدم آخر، لكن API يقبل الطلب إذا عرف العميل المعرّف. أين يجب إصلاح الخلل؟",
                ["إخفاء الزر بلون الخلفية", "فرض التفويض وملكية المورد في الخادم عند كل طلب", "زيادة طول المعرّف", "الاعتماد على JavaScript فقط"],
                1,
                "إخفاء عناصر الواجهة لا يفرض صلاحيات؛ يجب على الخادم التحقق من المستخدم وملكية المورد.",
            ],
            [
                "استعلام قاعدة بيانات يضم قيمة أدخلها المستخدم. ما النمط الدفاعي الذي يفصل القيمة عن بنية SQL؟",
                ["بناء الاستعلام بدمج النصوص", "استخدام parameterized query", "تشفير الصفحة بـ CSS", "حذف علامات الاقتباس يدويًا فقط"],
                1,
                "الاستعلامات ذات المعاملات تفصل البيانات عن بنية SQL وتمنع تفسير القيمة كجزء من التعليمة.",
            ],
            [
                "يعرض التطبيق نصًا حرًا أدخله المستخدم داخل صفحة HTML. ما الاختيار الآمن عندما يكون المطلوب عرض النص كما هو؟",
                ["textContent", "innerHTML بلا تنقية", "eval", "document.write"],
                0,
                "اعرض النص عبر textContent؛ لا تفسره كـHTML أو JavaScript.",
            ],
        ],
    },
}


def assessment_step(key: str) -> dict[str, Any]:
    """Create a scored, scenario-based checkpoint for one learning track."""
    content = TRACK_ASSESSMENTS[key]
    return {
        "id": f"assessment_{key}",
        "track": content["track"],
        "title": content["title"],
        "goal": "قيّم قدرتك على اختيار حل مناسب في مواقف عملية، ثم راجع تفسير كل إجابة.",
        "body": content["body"],
        "tasks": content["tasks"],
        "quiz": content["quiz"],
    }


def balance_quiz_answers(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rotate correct-answer positions evenly by option count, deterministically."""
    next_position: dict[int, int] = {}
    balanced: list[dict[str, Any]] = []

    for step in steps:
        normalized = dict(step)
        questions = []
        for prompt, options, answer, explanation in step.get("quiz", []):
            option_count = len(options)
            target = next_position.get(option_count, 0) % option_count
            next_position[option_count] = next_position.get(option_count, 0) + 1

            reordered = list(options)
            correct_option = reordered.pop(answer)
            reordered.insert(target, correct_option)
            questions.append([prompt, reordered, target, explanation])

        if "quiz" in step:
            normalized["quiz"] = questions
        balanced.append(normalized)

    return balanced


def build_steps() -> list[dict[str, Any]]:
    """Assemble and order all lessons, labs, and readiness gates."""
    steps: list[dict[str, Any]] = []

    for filename, track, assessment_key in [
        ("05_Linux_Fundamentals_Interactive_Course.html", "Linux", "linux"),
        ("03_Bash_Interactive_Course.html", "Bash", "bash"),
        ("02_HTML_Interactive_Course.html", "HTML", "html"),
        ("08_CSS_Interactive_Course.html", "CSS", "css"),
        ("01_JavaScript_Interactive_Course.html", "JavaScript", "javascript"),
    ]:
        steps.extend(course(filename, track))
        steps.append(assessment_step(assessment_key))

    python_lessons = load_python_course()
    steps.extend(
        {
            "id": f"py{lesson['id']}",
            "track": "Python",
            "title": lesson["title"],
            "goal": lesson.get("summary"),
            "body": lesson["points"],
            "code": lesson.get("code"),
            "tasks": lesson["tasks"],
            "quiz": lesson["quiz"],
        }
        for lesson in python_lessons
    )
    steps.append(assessment_step("python"))
    steps.extend(course("04_C_Interactive_Course.html", "C"))
    steps.append(assessment_step("c"))

    steps.append(
        extra(
            "http",
            "HTTP بعمق",
            [
                "الطلب: method ومسار وheaders وbody. الرد: status وheaders وbody.",
                "الكوكيز: HttpOnly تمنع قراءتها من JavaScript، وSecure تقصرها على HTTPS، وSameSite تقلل CSRF.",
                "CORS يحدد من يقرأ الرد من المتصفح، وليس بديلًا عن التفويض.",
            ],
            "أي خاصية تمنع JavaScript من قراءة الكوكي؟",
            ["HttpOnly", "Secure", "SameSite"],
            "HttpOnly.",
        )
    )
    steps.extend(course("07_Security_Tools_Interactive_Guide.html", "الأدوات"))
    steps.append(assessment_step("tools"))
    steps.append(
        extra(
            "recon",
            "Recon داخل الـ scope",
            [
                "اقرأ سياسة البرنامج أولًا: الأصول المسموحة والممنوعة وحدود الأتمتة.",
                "اجمع subdomains وendpoints من المصادر المسموحة وملفات JavaScript.",
            ],
            "أول خطوة قبل أي فحص؟",
            ["قراءة الـ scope", "تشغيل فحص شامل", "تخمين كلمات السر"],
            "أي شيء خارج الـ scope ممنوع.",
        )
    )

    vulnerabilities = course("06_Common_Vulnerabilities_Interactive_Course.html", "الثغرات")
    labs_after = {
        1: [lab("idor", "لاب IDOR")],
        2: [lab("sqli", "لاب SQL Injection")],
        3: [lab("xss", "لاب XSS")],
        5: [lab("ssrf", "لاب SSRF")],
        6: [lab("path", "لاب Path Traversal")],
        8: [
            extra(
                "jwt",
                "JWT",
                [
                    "التوكن ثلاثة أجزاء: header وpayload وsignature، والأولان Base64 وليسا مشفرين."
                ],
                "هل payload الـ JWT سري؟",
                ["لا، يمكن فك ترميزه", "نعم"],
                "Base64 ليس تشفيرًا.",
            ),
            lab("jwt", "لاب JWT"),
        ],
    }
    for index, item in enumerate(vulnerabilities[:-1]):
        steps.append(item)
        steps.extend(labs_after.get(index, []))

    steps.extend(
        [
            extra(
                "logic",
                "Business logic وRace conditions",
                [
                    "أخطاء المنطق: القواعد نفسها ناقصة، مثل كمية سالبة.",
                    "Race condition: طلبان يمران من نفس الفحص قبل تحديث الحالة.",
                ],
                "لماذا تفوّتها الأدوات غالبًا؟",
                ["لأنها تحتاج فهم قواعد العمل", "لأنها غير خطيرة"],
                "الأداة لا تعرف القاعدة المقصودة.",
            ),
            lab("logic", "لاب Business logic"),
            lab("race", "لاب Race condition"),
            vulnerabilities[-1],
            assessment_step("vulnerabilities"),
            lab("report", "لاب كتابة التقرير"),
            lab("csrf", "لاب CSRF"),
            lab("cors", "لاب CORS"),
            lab("mass", "لاب Mass assignment"),
            gate(
                "g1",
                "PortSwigger: التحكم في الوصول",
                [
                    "حليت كل labs مستوى Apprentice في Access control وAuthentication",
                    "حليت 3 labs مستوى Practitioner بدون الحل",
                ],
            ),
            gate(
                "g2",
                "PortSwigger: الحقن وAPI",
                [
                    "حليت labs في SQLi وXSS وSSRF وCSRF",
                    "حليت labs في API testing وJWT وRace conditions",
                ],
            ),
            gate(
                "g3",
                "أول برنامج على HackerOne",
                [
                    "قرأت السياسة والـ scope والممنوعات",
                    "اخترت برنامجًا بأصول واسعة واختبرت بحسابين أنا أنشأتهما",
                    "قرأت 10 تقارير من Hacktivity",
                    "التزمت بحدود الأتمتة",
                ],
            ),
        ]
    )
    return balance_quiz_answers(steps)


def validate_steps(steps: list[dict[str, Any]]) -> None:
    """Fail the build early when the source content is incomplete or malformed."""
    if not steps:
        raise ValueError("No learning steps were generated")

    seen_ids: set[str] = set()
    for index, step in enumerate(steps):
        prefix = f"Step {index + 1}"
        for field in ("id", "track", "title"):
            if not isinstance(step.get(field), str) or not step[field].strip():
                raise ValueError(f"{prefix}: {field} must be a non-empty string")

        if step["id"] in seen_ids:
            raise ValueError(f"{prefix}: duplicate id {step['id']!r}")
        seen_ids.add(step["id"])

        if "lab" in step:
            if step["lab"] not in LAB_IDS:
                raise ValueError(f"{prefix}: unknown lab {step['lab']!r}")
            continue

        if not isinstance(step.get("body"), list) or not all(
            isinstance(paragraph, str) for paragraph in step["body"]
        ):
            raise ValueError(f"{prefix}: body must be a list of strings")
        if not isinstance(step.get("tasks"), list) or not step["tasks"]:
            raise ValueError(f"{prefix}: tasks must be a non-empty list")
        if not isinstance(step.get("quiz"), list) or not step["quiz"]:
            raise ValueError(f"{prefix}: quiz must be a non-empty list")

        for question_number, question in enumerate(step["quiz"], start=1):
            if not isinstance(question, list) or len(question) != 4:
                raise ValueError(f"{prefix}: question {question_number} must have four fields")
            prompt, options, answer, explanation = question
            if not isinstance(prompt, str) or not prompt.strip():
                raise ValueError(f"{prefix}: question {question_number} has no prompt")
            if not isinstance(options, list) or len(options) < 2:
                raise ValueError(f"{prefix}: question {question_number} needs at least two options")
            if not isinstance(answer, int) or not 0 <= answer < len(options):
                raise ValueError(f"{prefix}: question {question_number} has an invalid answer index")
            if not isinstance(explanation, str) or not explanation.strip():
                raise ValueError(f"{prefix}: question {question_number} has no explanation")


def render_html(steps: list[dict[str, Any]] | None = None) -> str:
    """Render the validated steps into the browser application template."""
    content = steps if steps is not None else build_steps()
    validate_steps(content)
    serialized_steps = json.dumps(content, ensure_ascii=False).replace("</", "<\\/")

    template = APP_TEMPLATE.read_text(encoding="utf-8")
    marker = "/*STEPS*/"
    if template.count(marker) != 1:
        raise ValueError(f"{APP_TEMPLATE}: expected exactly one {marker} placeholder")

    rendered = template.replace(marker, serialized_steps)
    return rendered if rendered.endswith("\n") else rendered + "\n"


def main() -> None:
    html = render_html()
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(html, encoding="utf-8")
    print(f"Built {OUTPUT_FILE.relative_to(ROOT)} ({len(build_steps())} learning steps)")


if __name__ == "__main__":
    main()
