"""Local defensive API labs backed by real Python handlers and SQLite."""
from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import html
import hmac
import json
import secrets
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from typing import Any, Iterator

ALLOWED_ORIGINS = {
    "http://127.0.0.1:8000", "http://localhost:8000", "capacitor://localhost",
}
CSRF_FIXTURE_TOKEN = "nyxlearn-demo-csrf-token"
JWT_DEMO_KEY = b"NyxLearn-local-training-key-do-not-reuse"


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _unb64url(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def make_demo_jwt() -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url(json.dumps({
        "sub": "student-1001", "role": "student", "exp": 4102444800,
    }, separators=(",", ":")).encode())
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = _b64url(hmac.new(JWT_DEMO_KEY, signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"


class LocalDefensiveLabs:
    """Synthetic training records only. No lab issues an outbound network request."""

    def __init__(self) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="nyxlearn-labs-")
        self.db_path = Path(self._temp.name) / "labs.sqlite3"
        self._initialize()

    def close(self) -> None:
        self._temp.cleanup()

    def jwt_fixture(self) -> str:
        return make_demo_jwt()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._db() as db:
            db.executescript("""
                CREATE TABLE invoices (
                    invoice_id INTEGER PRIMARY KEY, owner_id TEXT NOT NULL, amount INTEGER NOT NULL
                );
                CREATE TABLE products (
                    product_id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL
                );
                CREATE TABLE comments (
                    comment_id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL
                );
                CREATE TABLE reports (
                    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL, steps TEXT NOT NULL, impact TEXT NOT NULL,
                    remediation TEXT NOT NULL
                );
                CREATE TABLE coupon_claims (
                    campaign_id TEXT PRIMARY KEY, student_id TEXT NOT NULL, claimed_at REAL NOT NULL
                );
            """)
            db.executemany(
                "INSERT INTO invoices(invoice_id, owner_id, amount) VALUES (?, ?, ?)",
                [(1001, "student-1001", 250), (1002, "student-1002", 400)],
            )
            db.executemany(
                "INSERT INTO products(product_id, name, category) VALUES (?, ?, ?)",
                [(1, "Keyboard", "accessories"), (2, "Mouse", "accessories"),
                 (3, "Notebook", "stationery")],
            )

    def _result(self, ok: bool, status: int, message: str, **details: Any) -> dict[str, Any]:
        return {"ok": ok, "status": status, "message": message, "details": details}

    def attempt(self, lab_id: str, values: list[Any]) -> dict[str, Any]:
        if not isinstance(values, list) or not all(
            isinstance(x, (str, int, float, bool)) for x in values
        ):
            return self._result(False, 400, "صيغة المدخلات غير صحيحة.")
        handlers = {
            "csrf": self._csrf, "cors": self._cors, "mass": self._mass_assignment,
            "idor": self._idor, "sqli": self._parameterized_search, "xss": self._safe_comment,
            "path": self._safe_file, "ssrf": self._allowlisted_fetch, "jwt": self._jwt,
            "logic": self._business_rules, "race": self._race, "report": self._report,
        }
        handler = handlers.get(lab_id)
        if handler is None:
            return self._result(False, 404, "المعمل غير موجود.")
        try:
            return handler([str(value) for value in values])
        except (ValueError, TypeError, sqlite3.Error) as exc:
            return self._result(False, 400, f"تم رفض المدخل: {exc}")

    def _csrf(self, values: list[str]) -> dict[str, Any]:
        origin = values[0].strip() if values else ""
        token = values[1].strip() if len(values) > 1 else ""
        allowed = origin in ALLOWED_ORIGINS
        valid_token = hmac.compare_digest(token, CSRF_FIXTURE_TOKEN)
        if not (allowed and valid_token):
            return self._result(True, 200,
                "نجح الاختبار: الخادم رفض الطلب غير الصالح (403).",
                control_status=403, origin_allowed=allowed, token_valid=valid_token)
        return self._result(True, 200, "200 — قُبل الطلب بعد فحص Origin وCSRF token.")

    def _cors(self, values: list[str]) -> dict[str, Any]:
        origin = values[0].strip() if values else ""
        if origin not in ALLOWED_ORIGINS:
            return self._result(True, 200,
                "نجح الاختبار: لم يصدر الخادم CORS header لمصدر غير مسموح.",
                control_status=403, allow_origin=None, credentials=False)
        return self._result(True, 200, "المصدر مطابق لقائمة السماح الدقيقة.",
                            allow_origin=origin, credentials=True)

    def _mass_assignment(self, values: list[str]) -> dict[str, Any]:
        try:
            submitted = json.loads(values[0] if values else "{}")
        except json.JSONDecodeError:
            return self._result(False, 400, "JSON غير صالح.")
        if not isinstance(submitted, dict):
            return self._result(False, 400, "يجب إرسال كائن JSON.")
        allowed_fields = {"display_name"}
        rejected = sorted(set(submitted) - allowed_fields)
        if rejected:
            return self._result(True, 200, "نجح الاختبار: الخادم رفض الحقول المحمية أو غير المعروفة.",
                                control_status=403,
                                accepted_fields=sorted(set(submitted) & allowed_fields),
                                rejected_fields=rejected)
        return self._result(True, 200, "تم تحديث الحقول المسموح بها فقط.",
                            accepted_fields=sorted(submitted))

    def _idor(self, values: list[str]) -> dict[str, Any]:
        try:
            invoice_id = int(values[0]) if values else -1
        except ValueError:
            return self._result(False, 400, "معرّف الفاتورة يجب أن يكون رقمًا.")
        with self._db() as db:
            row = db.execute(
                "SELECT invoice_id, amount FROM invoices WHERE invoice_id = ? AND owner_id = ?",
                (invoice_id, "student-1001"),
            ).fetchone()
        if row is None:
            return self._result(True, 200,
                "نجح الاختبار: الخادم منع قراءة سجل لا يملكه الحساب (403).",
                control_status=403)
        return self._result(True, 200, "الفاتورة تخص الحساب التجريبي الحالي.",
                            invoice_id=row["invoice_id"], amount=row["amount"])

    def _parameterized_search(self, values: list[str]) -> dict[str, Any]:
        query = values[0].strip() if values else ""
        if len(query) > 100:
            return self._result(False, 400, "مصطلح البحث أطول من الحد المسموح.")
        with self._db() as db:
            rows = db.execute(
                "SELECT product_id, name, category FROM products WHERE name LIKE ? ORDER BY product_id",
                (f"%{query}%",),
            ).fetchall()
        return self._result(True, 200, "تم تنفيذ البحث باستخدام SQL parameters.",
                            products=[dict(row) for row in rows], query_length=len(query))

    def _safe_comment(self, values: list[str]) -> dict[str, Any]:
        comment = values[0] if values else ""
        if len(comment) > 500:
            return self._result(False, 400, "التعليق أطول من 500 حرف.")
        with self._db() as db:
            cursor = db.execute("INSERT INTO comments(body) VALUES (?)", (comment,))
            comment_id = cursor.lastrowid
        return self._result(True, 201, "حُفظ التعليق كنص؛ الواجهة تعرضه باستخدام textContent.",
                            comment_id=comment_id, display_text=html.escape(comment, quote=True),
                            render_mode="textContent")

    def _safe_file(self, values: list[str]) -> dict[str, Any]:
        fixtures = {
            "guide.txt": "دليل التدريب المحلي: اقرأ الملفات المسموح بها فقط.",
            "readme.txt": "NyxLearn defensive lab fixture.",
        }
        filename = values[0].strip() if values else ""
        if filename not in fixtures:
            return self._result(True, 200,
                "نجح الاختبار: الخادم رفض ملفًا خارج القائمة المسموحة (403).",
                control_status=403)
        return self._result(True, 200, "تمت قراءة ملف fixture مسموح.",
                            filename=filename, content=fixtures[filename])

    def _allowlisted_fetch(self, values: list[str]) -> dict[str, Any]:
        parsed = urlsplit(values[0].strip() if values else "")
        if parsed.scheme != "https" or parsed.hostname != "docs.nyx.test" or parsed.path != "/guide":
            return self._result(True, 200,
                "نجح الاختبار: تم رفض الوجهة غير المسموحة دون إجراء اتصال خارجي.",
                control_status=403)
        return self._result(True, 200,
            "تم إرجاع fixture محلي مطابق لقائمة السماح؛ لم يُفتح أي اتصال شبكي.",
            content="دليل HTTP المحلي: افحص حالة الاستجابة والرؤوس.")

    def _jwt(self, values: list[str]) -> dict[str, Any]:
        parts = (values[0].strip() if values else "").split(".")
        if len(parts) != 3 or not all(parts):
            return self._result(False, 401, "JWT غير صالح: البنية أو التوقيع مفقود.")
        try:
            header = json.loads(_unb64url(parts[0]))
            payload = json.loads(_unb64url(parts[1]))
            signature = _unb64url(parts[2])
            if not isinstance(header, dict) or not isinstance(payload, dict):
                raise ValueError("JWT parts must be JSON objects")
            expected = hmac.new(
                JWT_DEMO_KEY, f"{parts[0]}.{parts[1]}".encode("ascii"), hashlib.sha256
            ).digest()
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return self._result(False, 401, "JWT غير صالح: تعذر تحليل الأجزاء.")
        if header.get("alg") != "HS256":
            return self._result(False, 401, "JWT مرفوض: الخوارزمية غير مطابقة للسياسة.")
        if not hmac.compare_digest(signature, expected):
            return self._result(False, 401, "JWT مرفوض: التوقيع غير صحيح.")
        try:
            expiry = int(payload.get("exp", 0))
        except (ValueError, TypeError):
            expiry = 0
        if expiry <= int(time.time()):
            return self._result(False, 401, "JWT منتهي الصلاحية.")
        return self._result(True, 200, "تم التحقق من التوقيع والخوارزمية والصلاحية.",
                            subject=payload.get("sub"), role=payload.get("role"))

    def _business_rules(self, values: list[str]) -> dict[str, Any]:
        try:
            quantity = int(values[0]) if values else 0
        except ValueError:
            return self._result(False, 400, "الكمية يجب أن تكون عددًا صحيحًا.")
        stock, price, max_order = 5, 100, 500
        total = quantity * price
        if quantity < 1 or quantity > stock or total > max_order:
            return self._result(True, 200,
                "نجح الاختبار: الخادم رفض الطلب غير المطابق لقواعد الكمية والمخزون.",
                control_status=422, quantity=quantity, total=total, stock=stock)
        return self._result(True, 200, "الطلب مقبول بعد التحقق من قواعد العمل.",
                            quantity=quantity, total=total, stock=stock)

    def _claim_coupon(self, campaign_id: str) -> bool:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    "INSERT INTO coupon_claims(campaign_id, student_id, claimed_at) VALUES (?, ?, ?)",
                    (campaign_id, "student-1001", time.time()),
                )
                db.execute("COMMIT")
                return True
            except sqlite3.IntegrityError:
                db.execute("ROLLBACK")
                return False

    def _race(self, values: list[str]) -> dict[str, Any]:
        workers = 20
        campaign_id = secrets.token_hex(12)
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(lambda _: self._claim_coupon(campaign_id), range(workers)))
        accepted = sum(results)
        blocked = workers - accepted
        passed = accepted == 1 and blocked == workers - 1
        return self._result(passed, 200 if passed else 500,
            "نجح الاختبار: مطالبة واحدة فقط قُبلت من 20 طلبًا متزامنًا." if passed
            else "فشل اختبار الذرّية: عدد المطالبات المقبولة غير متوقع.",
            requests=workers, accepted=accepted, blocked=blocked)

    def _report(self, values: list[str]) -> dict[str, Any]:
        names = ("title", "steps", "impact", "remediation")
        fields = (values + ["", "", "", ""])[:4]
        report = dict(zip(names, [item.strip() for item in fields]))
        missing = [name for name, value in report.items() if len(value) < 12]
        if missing:
            return self._result(False, 422, "التقرير ناقص: كل قسم يحتاج 12 حرفًا على الأقل.",
                                missing_fields=missing)
        with self._db() as db:
            cursor = db.execute(
                "INSERT INTO reports(title, steps, impact, remediation) VALUES (?, ?, ?, ?)",
                tuple(report[name] for name in names),
            )
            report_id = cursor.lastrowid
        return self._result(True, 201, "تم حفظ تقرير تدريبي محلي مع أقسامه الأربعة.",
                            report_id=report_id, sections=list(names))
