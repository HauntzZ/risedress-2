from datetime import date, datetime
from io import BytesIO
import json
import os

from flask import flash, redirect, render_template, request, session, url_for


def _cell_text(value):
    return " ".join(str(value or "").replace("\n", " ").split()).strip()


def _as_number(value, default=0.0):
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _excel_rows(raw, filename):
    ext = os.path.splitext(filename.lower())[1]
    rows = []
    if ext == ".xls":
        import xlrd
        book = xlrd.open_workbook(file_contents=raw)
        sheet_name = next((s for s in book.sheet_names() if s.strip().lower() == "periode salary"), book.sheet_names()[0])
        sheet = book.sheet_by_name(sheet_name)
        for r in range(sheet.nrows):
            values = []
            for c in range(sheet.ncols):
                cell = sheet.cell(r, c)
                value = cell.value
                if cell.ctype == xlrd.XL_CELL_DATE:
                    value = xlrd.xldate.xldate_as_datetime(value, book.datemode)
                values.append(value)
            rows.append(values)
    elif ext == ".xlsx":
        import openpyxl
        book = openpyxl.load_workbook(BytesIO(raw), data_only=True, read_only=True)
        sheet_name = next((s for s in book.sheetnames if s.strip().lower() == "periode salary"), book.sheetnames[0])
        sheet = book[sheet_name]
        rows = [list(row) for row in sheet.iter_rows(values_only=True)]
        book.close()
    else:
        raise ValueError("Format file harus .xls atau .xlsx.")
    return rows


def _parse_ot_workbook(raw, filename):
    rows = _excel_rows(raw, filename)
    def text_at(r, c=0):
        return _cell_text(rows[r][c] if r < len(rows) and c < len(rows[r]) else "")
    def norm(value):
        return _cell_text(value).upper()

    header = next((i for i, row in enumerate(rows)
                   if norm(row[0] if row else "") == "SECTION"
                   and len(row) > 1 and norm(row[1]).startswith("MP")), -1)
    if header < 0:
        raise ValueError("Header SECTION / MP ALL tidak ditemukan pada sheet Periode salary.")

    header_values = rows[header]
    def find_col(pattern):
        import re
        for i, value in enumerate(header_values):
            if re.search(pattern, _cell_text(value), re.I):
                return i
        raise ValueError("Kolom wajib tidak ditemukan: " + pattern)

    mp_col = find_col(r"^MP ALL$")
    budget_col = find_col(r"^BUDGET OT CALC")
    cumulative_col = find_col(r"^CUMM?ULATIVE BUDGET")
    date_row = rows[header + 1] if header + 1 < len(rows) else []
    date_cols = []
    for col, value in enumerate(date_row):
        if isinstance(value, (datetime, date)):
            dt = value.date() if isinstance(value, datetime) else value
            date_cols.append((dt.isoformat(), col))
        elif isinstance(value, (int, float)) and value > 40000:
            from datetime import timedelta
            dt = datetime(1899, 12, 30) + timedelta(days=float(value))
            date_cols.append((dt.date().isoformat(), col))
    if not date_cols:
        raise ValueError("Tanggal harian tidak terbaca pada baris setelah header.")

    def info(label):
        for row in rows[:header]:
            if norm(row[0] if row else "") == label.upper():
                return _as_number(row[1] if len(row) > 1 else None, 0)
        return 0

    hk_total = info("Total Hari Kerja")
    hk = info("Hari Kerja Berjalan")
    if hk_total <= 0 or hk <= 0:
        raise ValueError("Total Hari Kerja atau Hari Kerja Berjalan tidak terbaca.")

    def read_block(start):
        result = []
        for r in range(start, len(rows)):
            name = text_at(r)
            if norm(name) == "TOTAL":
                return result
            if name and norm(name) != "SECTION":
                result.append({"name": name, "row": rows[r]})
        return result

    main = read_block(header + 2)
    if not main:
        raise ValueError("Data section OT tidak ditemukan.")
    all_title = next((i for i, row in enumerate(rows)
                      if any("OVERTIME MAN POWER ALL IN" in norm(v) for v in row if v not in (None, ""))), -1)
    all_rows = []
    if all_title >= 0:
        all_header = next((i for i in range(all_title + 1, min(all_title + 7, len(rows)))
                           if norm(rows[i][0] if rows[i] else "") == "SECTION"), -1)
        if all_header >= 0:
            all_rows = read_block(all_header + 2)

    def key(value):
        return " ".join(_cell_text(value).upper().split())

    sections = []
    for item in main:
        row = item["row"]
        if len(row) <= max(mp_col, budget_col, cumulative_col):
            raise ValueError("Struktur kolom tidak lengkap pada section " + item["name"])
        all_item = next((x for x in all_rows if key(x["name"]) == key(item["name"])), None)
        all_data = all_item["row"] if all_item else []
        sections.append({
            "name": item["name"],
            "mp": _as_number(row[mp_col]),
            "budget": _as_number(row[budget_col]),
            "cum": _as_number(row[cumulative_col]),
            "reg": [_as_number(row[col] if col < len(row) else 0) for _, col in date_cols],
            "all": [_as_number(all_data[col] if col < len(all_data) else 0) for _, col in date_cols],
        })

    unmatched = [x["name"] for x in all_rows if not any(key(s["name"]) == key(x["name"]) for s in sections)]
    if unmatched:
        raise ValueError("Section All In tidak cocok: " + ", ".join(unmatched))

    last = -1
    for i in range(len(date_cols)):
        if any(s["reg"][i] + s["all"][i] > 0 for s in sections):
            last = i
    if last < 0:
        raise ValueError("Actual OT belum ditemukan pada file.")
    first_date = date.fromisoformat(date_cols[0][0])
    return {
        "period": first_date.strftime("%Y-%m"),
        "label": first_date.strftime("%B %Y"),
        "hk": hk,
        "hkTotal": hk_total,
        "dates": [d for d, _ in date_cols],
        "last": last,
        "sections": sections,
        "uploaded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "filename": filename,
    }


def _ensure_ot_table(conn):
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS ot_monitoring_reports (
                period VARCHAR(7) NOT NULL PRIMARY KEY,
                label VARCHAR(80) NOT NULL,
                payload_json LONGTEXT NOT NULL,
                uploaded_by VARCHAR(190) NULL,
                updated_at DATETIME NOT NULL
            ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
        """)
    conn.commit()


def register_ot_routes(app):
    @app.route("/ot-monitoring")
    def ot_monitoring():
        from app import get_db_conn
        conn = get_db_conn()
        try:
            _ensure_ot_table(conn)
            with conn.cursor() as cur:
                cur.execute("SELECT period, label, payload_json, uploaded_by, updated_at FROM ot_monitoring_reports ORDER BY period DESC")
                records = cur.fetchall()
        finally:
            conn.close()

        reports = []
        for row in records:
            try:
                payload = json.loads(row["payload_json"])
                payload["updated_label"] = row["updated_at"].strftime("%d %b %Y, %H:%M WIB") if hasattr(row["updated_at"], "strftime") else str(row["updated_at"])
                payload["uploaded_by"] = row.get("uploaded_by") or "-"
                reports.append(payload)
            except (TypeError, ValueError):
                continue

        selected_period = request.args.get("period") or (reports[0]["period"] if reports else "")
        selected = next((r for r in reports if r["period"] == selected_period), None)
        selected_section = request.args.get("section", "")
        if selected and selected_section:
            selected = dict(selected)
            selected["sections"] = [s for s in selected["sections"] if s["name"] == selected_section]

        return render_template(
            "ot_monitoring.html",
            reports=reports,
            report=selected,
            selected_period=selected_period,
            selected_section=selected_section,
            user_email=session.get("user_email"),
        )

    @app.route("/input-harian/upload-ot", methods=["POST"])
    def upload_ot_excel():
        if not session.get("user_email") or session.get("user_role") not in {"admin", "ie_input"}:
            flash("Silakan login dengan akun IE/Admin untuk upload OT Monitoring.", "error")
            return redirect(url_for("login", next=url_for("input_harian")))
        file = request.files.get("ot_excel_file")
        if not file or not file.filename:
            flash("Pilih file Kontrol OT terlebih dahulu.", "error")
            return redirect(url_for("input_harian"))
        filename = os.path.basename(file.filename)
        if os.path.splitext(filename.lower())[1] not in {".xls", ".xlsx"}:
            flash("File Kontrol OT harus berformat .xls atau .xlsx.", "error")
            return redirect(url_for("input_harian"))
        raw = file.read()
        if not raw or len(raw) > 20 * 1024 * 1024:
            flash("File kosong atau melebihi batas 20 MB.", "error")
            return redirect(url_for("input_harian"))
        try:
            payload = _parse_ot_workbook(raw, filename)
            from app import get_db_conn
            conn = get_db_conn()
            try:
                _ensure_ot_table(conn)
                with conn.cursor() as cur:
                    cur.execute("""
                        INSERT INTO ot_monitoring_reports (period, label, payload_json, uploaded_by, updated_at)
                        VALUES (%s, %s, %s, %s, NOW())
                        ON DUPLICATE KEY UPDATE
                            label = VALUES(label),
                            payload_json = VALUES(payload_json),
                            uploaded_by = VALUES(uploaded_by),
                            updated_at = NOW()
                    """, (
                        payload["period"],
                        payload["label"],
                        json.dumps(payload, ensure_ascii=False),
                        session.get("user_email"),
                    ))
                conn.commit()
            finally:
                conn.close()
            flash(f"OT Monitoring {payload['label']} berhasil diperbarui dari {filename}.", "success")
            return redirect(url_for("ot_monitoring", period=payload["period"]))
        except Exception as exc:
            app.logger.exception("OT Monitoring Excel upload failed")
            flash("Upload OT gagal diproses: " + str(exc), "error")
            return redirect(url_for("input_harian"))
