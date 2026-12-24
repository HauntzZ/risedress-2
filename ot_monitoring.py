from datetime import date, datetime, timezone
from io import BytesIO
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from flask import flash, redirect, render_template, request, session, url_for
from werkzeug.utils import secure_filename


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
EXCEL_SCAN_ROWS = 80
OT_GROUPS = [
    ("Sewing", re.compile(r"^SEWING", re.I)),
    ("Cutting", re.compile(r"^CUTTING", re.I)),
    ("Finishing", re.compile(r"^FINISHING", re.I)),
    ("Sample", re.compile(r"^SAMPLE", re.I)),
    ("IE", re.compile(r"STUDY", re.I)),
    ("PPMC", re.compile(r"^(PPMC|PLANNING)", re.I)),
    ("After Wash", re.compile(r"WASH", re.I)),
]


def _cell_text(value):
    return " ".join(str(value or "").replace("\n", " ").split()).strip()


def _as_number(value, default=0.0):
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _section_group(name):
    for label, pattern in OT_GROUPS:
        if pattern.search(_cell_text(name)):
            return label
    return "Others"


def _excel_rows(raw, filename):
    ext = os.path.splitext(filename.lower())[1]
    rows = []

    if ext == ".xls":
        import xlrd

        book = xlrd.open_workbook(
            file_contents=raw,
            on_demand=True,
            ragged_rows=True,
        )
        try:
            sheet_name = next(
                (s for s in book.sheet_names() if s.strip().lower() == "periode salary"),
                book.sheet_names()[0],
            )
            sheet = book.sheet_by_name(sheet_name)
            for row_index in range(min(sheet.nrows, EXCEL_SCAN_ROWS)):
                values = []
                for col_index in range(sheet.row_len(row_index)):
                    cell = sheet.cell(row_index, col_index)
                    value = cell.value
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        value = xlrd.xldate.xldate_as_datetime(value, book.datemode)
                    values.append(value)
                rows.append(values)
        finally:
            book.release_resources()

    elif ext == ".xlsx":
        import openpyxl

        book = openpyxl.load_workbook(
            BytesIO(raw),
            data_only=True,
            read_only=True,
        )
        try:
            sheet_name = next(
                (s for s in book.sheetnames if s.strip().lower() == "periode salary"),
                book.sheetnames[0],
            )
            sheet = book[sheet_name]
            rows = [
                list(row)
                for row in sheet.iter_rows(
                    min_row=1,
                    max_row=min(sheet.max_row or EXCEL_SCAN_ROWS, EXCEL_SCAN_ROWS),
                    values_only=True,
                )
            ]
        finally:
            book.close()
    else:
        raise ValueError("Format file harus .xls atau .xlsx.")

    return rows


def _parse_ot_workbook(raw, filename):
    rows = _excel_rows(raw, filename)

    def text_at(row_index, col_index=0):
        if row_index >= len(rows) or col_index >= len(rows[row_index]):
            return ""
        return _cell_text(rows[row_index][col_index])

    def norm(value):
        return _cell_text(value).upper()

    header = next(
        (
            i for i, row in enumerate(rows)
            if norm(row[0] if row else "") == "SECTION"
            and len(row) > 1
            and norm(row[1]).startswith("MP")
        ),
        -1,
    )
    if header < 0:
        raise ValueError("Header SECTION / MP ALL tidak ditemukan pada sheet Periode salary.")

    header_values = rows[header]

    def find_col(pattern):
        for index, value in enumerate(header_values):
            if re.search(pattern, _cell_text(value), re.I):
                return index
        raise ValueError("Kolom wajib tidak ditemukan: " + pattern)

    mp_col = find_col(r"^MP ALL$")
    budget_col = find_col(r"^BUDGET OT CALC")
    cumulative_col = find_col(r"^CUMM?ULATIVE BUDGET")

    date_row = rows[header + 1] if header + 1 < len(rows) else []
    date_cols = []
    for col_index, value in enumerate(date_row):
        if isinstance(value, (datetime, date)):
            day_value = value.date() if isinstance(value, datetime) else value
            date_cols.append((day_value.isoformat(), col_index))
        elif isinstance(value, (int, float)) and value > 40000:
            from datetime import timedelta
            day_value = datetime(1899, 12, 30) + timedelta(days=float(value))
            date_cols.append((day_value.date().isoformat(), col_index))

    if not date_cols:
        raise ValueError("Tanggal harian tidak terbaca pada baris setelah header.")

    def info(label):
        for row in rows[:header]:
            if norm(row[0] if row else "") == label.upper():
                return _as_number(row[1] if len(row) > 1 else None, 0)
        return 0

    working_days_total = info("Total Hari Kerja")
    working_days_elapsed = info("Hari Kerja Berjalan")
    if working_days_total <= 0 or working_days_elapsed <= 0:
        raise ValueError("Total Hari Kerja atau Hari Kerja Berjalan tidak terbaca.")

    def read_block(start):
        result = []
        for row_index in range(start, len(rows)):
            name = text_at(row_index)
            if norm(name) == "TOTAL":
                return result
            if name and norm(name) != "SECTION":
                result.append({"name": name, "row": rows[row_index]})
        raise ValueError("Baris TOTAL tidak ditemukan pada blok OT.")

    main_rows = read_block(header + 2)
    if not main_rows:
        raise ValueError("Data section OT tidak ditemukan.")

    all_title = next(
        (
            i for i, row in enumerate(rows)
            if any("OVERTIME MAN POWER ALL IN" in norm(value) for value in row if value not in (None, ""))
        ),
        -1,
    )
    all_rows = []
    if all_title >= 0:
        all_header = next(
            (
                i for i in range(all_title + 1, min(all_title + 7, len(rows)))
                if norm(rows[i][0] if rows[i] else "") == "SECTION"
            ),
            -1,
        )
        if all_header >= 0:
            all_rows = read_block(all_header + 2)

    def key(value):
        return " ".join(_cell_text(value).upper().split())

    sections = []
    for item in main_rows:
        row = item["row"]
        if len(row) <= max(mp_col, budget_col, cumulative_col):
            raise ValueError("Struktur kolom tidak lengkap pada section " + item["name"])

        all_item = next((x for x in all_rows if key(x["name"]) == key(item["name"])), None)
        all_data = all_item["row"] if all_item else []
        sections.append({
            "name": item["name"],
            "group": _section_group(item["name"]),
            "mp": _as_number(row[mp_col]),
            "budget": _as_number(row[budget_col]),
            "cum": _as_number(row[cumulative_col]),
            "reg": [_as_number(row[col] if col < len(row) else 0) for _, col in date_cols],
            "all": [_as_number(all_data[col] if col < len(all_data) else 0) for _, col in date_cols],
        })

    unmatched = [
        item["name"] for item in all_rows
        if not any(key(section["name"]) == key(item["name"]) for section in sections)
    ]
    if unmatched:
        raise ValueError("Section All In tidak cocok: " + ", ".join(unmatched))

    last = -1
    for index in range(len(date_cols)):
        if any(section["reg"][index] + section["all"][index] > 0 for section in sections):
            last = index
    if last < 0:
        raise ValueError("Actual OT belum ditemukan pada file.")

    first_date = date.fromisoformat(date_cols[0][0])
    return {
        "period": first_date.strftime("%Y-%m"),
        "label": first_date.strftime("%B %Y"),
        "hk": working_days_elapsed,
        "hkTotal": working_days_total,
        "rate": 2940088 / 173,
        "dates": [day for day, _ in date_cols],
        "last": last,
        "sections": sections,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "filename": filename,
    }


def _auth_token_data():
    encrypted = session.get("supabase_auth_tokens")
    if not encrypted:
        raise RuntimeError("Sesi login Supabase tidak ditemukan. Silakan login kembali.")
    from auth_tokens import decrypt_auth_tokens
    tokens = decrypt_auth_tokens(encrypted)
    if not tokens.get("access_token") or not tokens.get("refresh_token"):
        raise RuntimeError("Sesi autentikasi tidak lengkap. Silakan login kembali.")
    return tokens


def _refresh_auth_tokens(tokens):
    supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    publishable_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    if not supabase_url or not publishable_key:
        raise RuntimeError("Konfigurasi Supabase Auth belum lengkap.")
    req = Request(
        f"{supabase_url}/auth/v1/token?grant_type=refresh_token",
        data=json.dumps({"refresh_token": tokens["refresh_token"]}).encode("utf-8"),
        headers={
            "apikey": publishable_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=20) as response:
            refreshed = json.loads(response.read().decode("utf-8"))
    except HTTPError:
        raise RuntimeError("Sesi login telah berakhir. Silakan login kembali.") from None
    except (URLError, TimeoutError, json.JSONDecodeError):
        raise RuntimeError("Layanan autentikasi Supabase tidak dapat dihubungi.") from None

    from auth_tokens import encrypt_auth_tokens
    updated = {
        "access_token": refreshed.get("access_token"),
        "refresh_token": refreshed.get("refresh_token") or tokens["refresh_token"],
        "expires_at": refreshed.get("expires_at"),
    }
    if not updated["access_token"]:
        raise RuntimeError("Supabase tidak mengembalikan access token baru.")
    session["supabase_auth_tokens"] = encrypt_auth_tokens(updated)
    session.modified = True
    return updated


def _get_valid_auth_tokens():
    tokens = _auth_token_data()
    expires_at = _as_number(tokens.get("expires_at"), 0)
    if expires_at and expires_at <= datetime.now(timezone.utc).timestamp() + 60:
        return _refresh_auth_tokens(tokens)
    return tokens


def _supabase_request(path, method="GET", payload=None, prefer=None):
    supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    publishable_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    if not supabase_url or not publishable_key:
        raise RuntimeError("SUPABASE_URL atau SUPABASE_PUBLISHABLE_KEY belum dikonfigurasi.")
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None

    def send(access_token):
        headers = {
            "apikey": publishable_key,
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if prefer:
            headers["Prefer"] = prefer
        req = Request(
            f"{supabase_url}/rest/v1/{path}",
            data=data,
            headers=headers,
            method=method,
        )
        with urlopen(req, timeout=20) as response:
            body = response.read()
            return json.loads(body.decode("utf-8")) if body else None

    tokens = _get_valid_auth_tokens()
    try:
        return send(tokens["access_token"])
    except HTTPError as exc:
        if exc.code != 401:
            raise RuntimeError(f"Supabase OT database request gagal (HTTP {exc.code}).") from None
        refreshed = _refresh_auth_tokens(tokens)
        try:
            return send(refreshed["access_token"])
        except HTTPError as retry_exc:
            raise RuntimeError(f"Supabase OT database request gagal (HTTP {retry_exc.code}).") from None
    except (URLError, TimeoutError, json.JSONDecodeError):
        raise RuntimeError("Supabase OT database tidak dapat dihubungi.") from None


def _supabase_public_read(path):
    supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    publishable_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    if not supabase_url or not publishable_key:
        raise RuntimeError("Konfigurasi Supabase belum lengkap.")
    req = Request(
        f"{supabase_url}/rest/v1/{path}",
        headers={
            "apikey": publishable_key,
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urlopen(req, timeout=20) as response:
            body = response.read()
            return json.loads(body.decode("utf-8")) if body else None
    except HTTPError as exc:
        raise RuntimeError(f"Supabase OT database request gagal (HTTP {exc.code}).") from None
    except (URLError, TimeoutError, json.JSONDecodeError):
        raise RuntimeError("Supabase OT database tidak dapat dihubungi.") from None


def _load_ot_reports():
    query = urlencode({
        "select": "period,label,payload,uploaded_by_email,updated_at",
        "order": "period.desc",
    })
    rows = _supabase_public_read(f"ot_monitoring_reports?{query}") or []
    reports = []
    for row in rows:
        payload = row.get("payload")
        if not isinstance(payload, dict):
            continue
        report = dict(payload)
        report["period"] = row.get("period") or report.get("period")
        report["label"] = row.get("label") or report.get("label")
        report["uploaded_by"] = row.get("uploaded_by_email") or "-"
        raw_updated = row.get("updated_at") or report.get("uploaded_at") or ""
        try:
            parsed = datetime.fromisoformat(str(raw_updated).replace("Z", "+00:00"))
            report["updated_label"] = parsed.astimezone(ZoneInfo("Asia/Jakarta")).strftime("%d %b %Y, %H:%M WIB")
        except (TypeError, ValueError):
            report["updated_label"] = str(raw_updated)
        reports.append(report)
    return reports


def _aggregate_sections(sections, last):
    grouped = {}
    for section in sections:
        name = section.get("group") or _section_group(section.get("name", ""))
        item = grouped.setdefault(name, {
            "name": name,
            "mp": 0.0,
            "budget": 0.0,
            "plan": 0.0,
            "regular": 0.0,
            "all_in": 0.0,
            "actual": 0.0,
        })
        regular = sum(section.get("reg", [])[:last + 1])
        all_in = sum(section.get("all", [])[:last + 1])
        item["mp"] += _as_number(section.get("mp"))
        item["budget"] += _as_number(section.get("budget"))
        item["plan"] += _as_number(section.get("cum"))
        item["regular"] += regular
        item["all_in"] += all_in
        item["actual"] += regular + all_in

    order = [label for label, _ in OT_GROUPS] + ["Others"]
    return [grouped[name] for name in order if name in grouped]


def register_ot_routes(app):
    @app.route("/ot-monitoring")
    def ot_monitoring():
        db_error = ""
        try:
            reports = _load_ot_reports()
        except RuntimeError as exc:
            app.logger.warning("OT Monitoring read failed: %s", str(exc))
            reports = []
            db_error = str(exc)

        selected_period = request.args.get("period") or (reports[0]["period"] if reports else "")
        selected_group = request.args.get("group", "")
        selected = next((item for item in reports if item.get("period") == selected_period), None)

        if selected:
            selected = dict(selected)
            all_sections = list(selected.get("sections") or [])
            if selected_group:
                visible_sections = [
                    section for section in all_sections
                    if _section_group(section.get("name", "")) == selected_group
                ]
            else:
                visible_sections = all_sections
            selected["all_sections"] = all_sections
            selected["sections"] = visible_sections
            selected["groups"] = _aggregate_sections(visible_sections, int(selected.get("last", -1)))
            selected["group_options"] = sorted(
                {_section_group(section.get("name", "")) for section in all_sections},
                key=lambda value: ([label for label, _ in OT_GROUPS] + ["Others"]).index(value),
            )

        return render_template(
            "ot_monitoring.html",
            reports=reports,
            report=selected,
            selected_period=selected_period,
            selected_group=selected_group,
            db_error=db_error,
            user_email=session.get("user_email"),
        )

    @app.route("/input-harian/upload-ot", methods=["POST"])
    def upload_ot_excel():
        if not session.get("user_email"):
            flash("Silakan login terlebih dahulu untuk upload OT Monitoring.", "error")
            return redirect(url_for("login", next=url_for("input_harian")))
        if session.get("user_role") not in {"admin", "ie_input"}:
            flash("Akun Anda tidak memiliki akses untuk upload OT Monitoring.", "error")
            return redirect(url_for("input_harian"))

        file = request.files.get("ot_excel_file")
        if not file or not file.filename:
            flash("Pilih file Kontrol OT terlebih dahulu.", "error")
            return redirect(url_for("input_harian"))

        filename = secure_filename(file.filename)
        if os.path.splitext(filename.lower())[1] not in {".xls", ".xlsx"}:
            flash("File Kontrol OT harus berformat .xls atau .xlsx.", "error")
            return redirect(url_for("input_harian"))

        raw = file.read(MAX_UPLOAD_BYTES + 1)
        if not raw or len(raw) > MAX_UPLOAD_BYTES:
            flash("File kosong atau melebihi batas 20 MB.", "error")
            return redirect(url_for("input_harian"))

        try:
            payload = _parse_ot_workbook(raw, filename)
            row = {
                "period": payload["period"],
                "label": payload["label"],
                "payload": payload,
                "uploaded_by": session.get("user_id") or None,
                "uploaded_by_email": session.get("user_email"),
                "filename": filename,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            _supabase_request(
                "ot_monitoring_reports?on_conflict=period",
                method="POST",
                payload=row,
                prefer="resolution=merge-duplicates,return=minimal",
            )
            flash(
                f"OT Monitoring {payload['label']} berhasil diperbarui dari {filename}.",
                "success",
            )
            return redirect(url_for("ot_monitoring", period=payload["period"]))
        except (ValueError, RuntimeError) as exc:
            flash("Upload OT gagal: " + str(exc), "error")
            return redirect(url_for("input_harian"))
        except Exception:
            app.logger.exception("OT Monitoring Excel upload failed")
            flash("Upload OT gagal diproses. Periksa format workbook dan coba kembali.", "error")
            return redirect(url_for("input_harian"))
