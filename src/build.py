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


def build_steps() -> list[dict[str, Any]]:
    """Assemble and order all lessons, labs, and readiness gates."""
    steps: list[dict[str, Any]] = []

    for filename, track in [
        ("05_Linux_Fundamentals_Interactive_Course.html", "Linux"),
        ("03_Bash_Interactive_Course.html", "Bash"),
        ("02_HTML_Interactive_Course.html", "HTML"),
        ("01_JavaScript_Interactive_Course.html", "JavaScript"),
    ]:
        steps.extend(course(filename, track))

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
    steps.extend(course("04_C_Interactive_Course.html", "C"))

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
    return steps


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
