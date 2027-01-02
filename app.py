from datetime import datetime, timedelta
from functools import wraps
import json
import math
import os
from urllib.parse import quote, urljoin, urlparse
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

from flask import Flask, flash, jsonify, redirect, render_template, request, session, url_for
import openpyxl
import pymysql
from pymysql.cursors import DictCursor

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-key-ganti-di-production")
app.permanent_session_lifetime = timedelta(hours=12)

BASE_DIR = os.path.dirname(__file__)
EXCEL_PATH = os.path.join(
    BASE_DIR,
    "Copy of 1. Sewing Performance Desember (update pakai ini).xlsx",
)
STORE_PATH = os.path.join(app.instance_path, "live_pulse_store.json")
WIB = ZoneInfo("Asia/Jakarta")

DB_CONFIG = {
    "host": os.environ.get("MYSQL_HOST", "127.0.0.1"),
    "port": int(os.environ.get("MYSQL_PORT", "3306")),
    "user": os.environ.get("MYSQL_USER", "root"),
    "password": os.environ.get("MYSQL_PASSWORD", ""),
    "database": os.environ.get("MYSQL_DB", "dress2_sewing"),
    "charset": "utf8mb4",
    "cursorclass": DictCursor,
    "autocommit": False,
    "connect_timeout": 5,
}


def _num(val, default=0.0):
    try:
        return float(val) if val is not None else default
    except (TypeError, ValueError):
        return default


def _norm_key(line_code, shift) -> str:
    return f"{str(line_code or '').strip().upper()}|{str(shift or '').strip().upper()}"


def _normalize_date(date_str: str | None) -> str:
    raw = (date_str or "").strip()
    if not raw:
        return datetime.now(WIB).strftime("%Y-%m-%d")
    try:
        return datetime.strptime(raw[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return datetime.now(WIB).strftime("%Y-%m-%d")


def _format_date_label(iso_date: str) -> str:
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        return iso_date


def _format_updated_at(raw_val: str | None) -> str:
    val = str(raw_val or "").strip()
    if not val:
        return "-"
    if len(val) in (5, 8) and val[2] == ":":
        return f"{val[:5]} WIB"
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(val[:19], fmt).replace(tzinfo=WIB)
            return dt.strftime("%d %b %Y, %H:%M WIB")
        except ValueError:
            continue
    return val


def _get_excel_updated_at() -> str:
    if not os.path.exists(EXCEL_PATH):
        return "-"
    ts = datetime.fromtimestamp(os.path.getmtime(EXCEL_PATH), tz=WIB)
    return ts.strftime("%d %b %Y, %H:%M WIB")


def _is_safe_url(target: str | None) -> bool:
    if not target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ("http", "https") and ref_url.netloc == test_url.netloc


def get_db_conn():
    return pymysql.connect(**DB_CONFIG)


def _supabase_json_request(url: str, headers: dict, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if payload is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Supabase request failed with status {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        raise RuntimeError("Supabase authentication service is unavailable") from None


def _refresh_supabase_session() -> bool:
    """Refresh the user's Supabase access token when the stored JWT expires."""
    supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    publishable_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
    refresh_token = session.get("supabase_refresh_token")
    if not supabase_url or not publishable_key or not refresh_token:
        return False
    url = f"{supabase_url}/auth/v1/token?grant_type=refresh_token"
    headers = {"apikey": publishable_key, "Content-Type": "application/json"}
    try:
        refreshed = _supabase_json_request(url, headers, {"refresh_token": refresh_token})
        access_token = refreshed.get("access_token")
        new_refresh_token = refreshed.get("refresh_token")
        if not access_token:
            return False
        session["supabase_access_token"] = access_token
        if new_refresh_token:
            session["supabase_refresh_token"] = new_refresh_token
        session.modified = True
        return True
    except Exception as exc:
        app.logger.warning("Supabase session refresh failed: %s", exc)
        return False


def _supabase_rest(table: str, method: str = "GET", query: str = "", payload=None, prefer: str = ""):
    supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    publishable_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
    if not supabase_url or not publishable_key:
        raise RuntimeError("Supabase backend configuration is incomplete")
    url = f"{supabase_url}/rest/v1/{table}" + (f"?{query}" if query else "")
    data = json.dumps(payload).encode("utf-8") if payload is not None else None

    def make_request():
        # Public read-only views may fall back to the publishable key when an
        # old browser session has an expired JWT but no refresh token.
        use_public_read = method.upper() == "GET" and session.get("supabase_public_read_fallback")
        bearer = publishable_key if use_public_read else (session.get("supabase_access_token") or publishable_key)
        headers = {
            "apikey": publishable_key,
            "Authorization": f"Bearer {bearer}",
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return urllib.request.Request(url, data=data, headers=headers, method=method)

    try:
        try:
            response = urllib.request.urlopen(make_request(), timeout=15)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code != 401:
                app.logger.error("Supabase %s %s failed (%s): %s", method, table, exc.code, detail)
                raise RuntimeError(f"Supabase database rejected the request ({exc.code})") from None

            refreshed = bool(session.get("supabase_refresh_token")) and _refresh_supabase_session()
            if refreshed:
                session.pop("supabase_public_read_fallback", None)
                app.logger.info("Supabase session refreshed after expired JWT; retrying %s %s", method, table)
                response = urllib.request.urlopen(make_request(), timeout=15)
            elif method.upper() == "GET":
                # RLS explicitly permits anon SELECT on the public monitoring
                # tables. Keep write requests authenticated; never downgrade them.
                session["supabase_public_read_fallback"] = True
                session.modified = True
                app.logger.warning("Expired Supabase session has no usable refresh token; retrying public read for %s", table)
                response = urllib.request.urlopen(make_request(), timeout=15)
            else:
                app.logger.error("Supabase %s %s failed (%s) and session refresh was unavailable: %s", method, table, exc.code, detail)
                raise RuntimeError("Sesi login kedaluwarsa. Silakan login ulang untuk menyimpan data.") from None

        with response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        app.logger.error("Supabase %s %s retry failed (%s): %s", method, table, exc.code, detail)
        raise RuntimeError(f"Supabase database rejected the request ({exc.code})") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        app.logger.error("Supabase connection failed: %s", exc)
        raise RuntimeError("Supabase database is unavailable") from None


def _supabase_login_email(username: str) -> str:
    # Username-only accounts use a reserved, non-deliverable email alias.
    # This avoids exposing or requiring a Supabase service-role key at runtime.
    normalized = username.strip().lower()
    if not normalized or not all(ch.isalnum() or ch in "._-" for ch in normalized):
        raise RuntimeError("Invalid username")
    return f"{normalized}@dress2-login.invalid"


def _get_supabase_profile_by_auth_user(user_id: str, access_token: str) -> dict | None:
    supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    publishable_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
    if not supabase_url or not publishable_key:
        raise RuntimeError("Supabase backend configuration is incomplete")

    query = quote(user_id, safe="")
    url = f"{supabase_url}/rest/v1/profiles?id=eq.{query}&select=id,email,username,role&limit=1"
    headers = {
        "apikey": publishable_key,
        "Authorization": f"Bearer {access_token}",
    }
    result = _supabase_json_request(url, headers)
    return result[0] if isinstance(result, list) and result else None


def _verify_supabase_password(email: str, password: str) -> dict:
    supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    publishable_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
    if not supabase_url or not publishable_key:
        raise RuntimeError("Supabase Auth configuration is incomplete")

    url = f"{supabase_url}/auth/v1/token?grant_type=password"
    headers = {
        "apikey": publishable_key,
        "Content-Type": "application/json",
    }
    return _supabase_json_request(url, headers, {"email": email, "password": password})


def _load_pulse_store() -> dict:
    if not os.path.exists(STORE_PATH):
        return {"schedules": {}, "hourly": [], "updated_at": ""}
    try:
        with open(STORE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            data.setdefault("schedules", {})
            data.setdefault("hourly", [])
            data.setdefault("updated_at", "")
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"schedules": {}, "hourly": [], "updated_at": ""}


def _save_pulse_store(data: dict) -> None:
    os.makedirs(os.path.dirname(STORE_PATH), exist_ok=True)
    tmp_path = f"{STORE_PATH}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, STORE_PATH)


def _load_pulse_store_by_date(tanggal: str) -> dict:
    target_date = _normalize_date(tanggal)
    store = _load_pulse_store()

    schedules = {}
    for k, v in (store.get("schedules") or {}).items():
        if not isinstance(v, dict):
            continue
        tgl = str(v.get("tanggal") or "").strip()[:10]
        if tgl == target_date:
            schedules[k] = v

    hourly = [
        h
        for h in (store.get("hourly") or [])
        if isinstance(h, dict) and str(h.get("tanggal") or "").strip()[:10] == target_date
    ]

    updated_at = ""
    if hourly:
        updated_at = hourly[-1].get("updated_at", "")
    elif schedules:
        updated_at = list(schedules.values())[-1].get("updated_at", "")

    return {"schedules": schedules, "hourly": hourly, "updated_at": updated_at}


def _load_pulse_from_db(tanggal: str | None = None) -> dict:
    target_date = _normalize_date(tanggal)
    sched_rows = _supabase_rest("d2_line_schedules", query="select=id,tanggal,line_code,shift,buyer_style,buyer,style,daily_plan,work_plan,working_min,start_time,updated_at&tanggal=eq." + target_date + "&order=line_code.asc,shift.asc") or []
    hourly_rows = _supabase_rest("d2_hourly_outputs", query="select=id,jam_ke,work_plan,actual_pcs,updated_at,schedule:d2_line_schedules!inner(tanggal,line_code,shift)&schedule.tanggal=eq." + target_date + "&order=id.asc") or []
    schedules = {}
    for r in sched_rows:
        line_code = str(r.get("line_code") or "").strip().upper()
        shift = str(r.get("shift") or "").strip().upper()
        schedules[_norm_key(line_code, shift)] = {
            "tanggal": str(r.get("tanggal") or "")[:10], "line_code": line_code, "shift": shift,
            "buyer_style": str(r.get("buyer_style") or ""), "buyer": str(r.get("buyer") or ""), "style": str(r.get("style") or ""), "daily_plan": _num(r.get("daily_plan"), 0),
            "work_plan": _num(r.get("work_plan"), 0), "working_min": int(_num(r.get("working_min"), 0)),
            "start_time": str(r.get("start_time") or "07:00"), "updated_at": str(r.get("updated_at") or ""),
        }
    hourly = []
    for h in hourly_rows:
        s = h.get("schedule") or {}
        hourly.append({"tanggal": str(s.get("tanggal") or "")[:10], "line_code": str(s.get("line_code") or "").upper(),
            "shift": str(s.get("shift") or "").upper(), "jam_ke": int(_num(h.get("jam_ke"), 1)),
            "work_plan": _num(h.get("work_plan"), 0), "actual_pcs": _num(h.get("actual_pcs"), 0),
            "updated_at": str(h.get("updated_at") or "")})
    updated_at = hourly[-1]["updated_at"] if hourly else (list(schedules.values())[-1].get("updated_at", "") if schedules else "")
    return {"schedules": schedules, "hourly": hourly, "updated_at": updated_at}


def _save_pulse_to_db(schedule: dict, hourly_entry: dict) -> bool:
    try:
        schedule_payload = {k: schedule.get(k) for k in ("tanggal","line_code","shift","buyer_style","buyer","style","daily_plan","work_plan","working_min","start_time","updated_at")}
        saved = _supabase_rest("d2_line_schedules", "POST", "on_conflict=tanggal,line_code,shift", [schedule_payload], "resolution=merge-duplicates,return=representation")
        if not saved:
            raise RuntimeError("Schedule upsert returned no row")
        schedule_id = saved[0]["id"]
        hourly_payload = {"schedule_id": schedule_id, "jam_ke": hourly_entry["jam_ke"], "work_plan": hourly_entry["work_plan"], "actual_pcs": hourly_entry["actual_pcs"], "updated_at": hourly_entry["updated_at"]}
        _supabase_rest("d2_hourly_outputs", "POST", "on_conflict=schedule_id,jam_ke", [hourly_payload], "resolution=merge-duplicates,return=minimal")
        return True
    except Exception as exc:
        app.logger.exception("Supabase save pulse failed: %s", exc)
        return False


def get_pulse_data(tanggal: str | None = None) -> dict:
    target_date = _normalize_date(tanggal)
    return _load_pulse_from_db(target_date)


def _latest_hourly_by_key(hourly: list[dict]) -> dict[str, float]:
    # Actual is a cumulative total per line for the whole production date,
    # not a separate cumulative total to be added for each shift.
    best_jam: dict[str, int] = {}
    best_updated: dict[str, str] = {}
    latest_val: dict[str, float] = {}
    for h in hourly:
        key = str(h.get("line_code") or "").strip().upper()
        if not key:
            continue
        jk = int(_num(h.get("jam_ke"), 0))
        updated = str(h.get("updated_at") or "")
        if key not in best_jam or (jk, updated) >= (best_jam[key], best_updated.get(key, "")):
            best_jam[key] = jk
            best_updated[key] = updated
            latest_val[key] = _num(h.get("actual_pcs"), 0)
    return latest_val


def login_required_for_input(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("user_email"):
            session["next_url"] = request.full_path if request.query_string else request.path
            flash("Silakan login terlebih dahulu untuk memasukkan data.", "error")
            return redirect(url_for("login", next=request.path))
        return view_func(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            if not session.get("user_email"):
                session["next_url"] = request.full_path if request.query_string else request.path
                flash("Silakan login terlebih dahulu untuk mengakses halaman ini.", "error")
                return redirect(url_for("login", next=request.path))
            if session.get("user_role") not in roles:
                flash("Akun Anda tidak memiliki akses ke halaman ini.", "error")
                return redirect(url_for("dashboard"))
            return view_func(*args, **kwargs)
        return wrapped
    return decorator


def load_excel_dashboard():
    fallback = {
        "kpi": {
            "periode_label": "01 – 17 Des 2026",
            "no_of_line": 20,
            "hari_kerja": 26,
            "actual_mtd": 59801,
            "plan_mtd": 68506,
            "ach_mtd": 0.8729,
            "net_var_mtd": -8705,
            "prod_mtd": 9.06,
            "prod_budget_mc": 8.57,
            "act_per_day": 3327,
            "plan_per_day": 4280,
            "prod_bulan": 118093,
            "mc_used_bulan": 13770,
        },
        "weekly": [],
        "trend": [],
        "chiefs": [],
        "lines": [],
    }
    if not os.path.exists(EXCEL_PATH):
        return fallback

    wb = openpyxl.load_workbook(EXCEL_PATH, data_only=True)
    try:
        ws_d = wb["DASHBOARD"]
        kpi = {
            "periode_label": "01 – 17 Des 2026",
            "no_of_line": _num(ws_d["F6"].value, 20),
            "hari_kerja": _num(ws_d["H8"].value, 26),
            "actual_mtd": _num(ws_d["B11"].value, 59801),
            "plan_mtd": _num(ws_d["B12"].value, 68506),
            "ach_mtd": _num(ws_d["D11"].value, 0.8729),
            "net_var_mtd": _num(ws_d["F11"].value, -8705),
            "prod_mtd": _num(ws_d["J11"].value, 9.06),
            "prod_budget_mc": _num(ws_d["F8"].value, 8.57),
            "act_per_day": _num(ws_d["B15"].value, 3327),
            "plan_per_day": _num(ws_d["D15"].value, 4280),
            "prod_bulan": _num(ws_d["B6"].value, 118093),
            "mc_used_bulan": _num(ws_d["H6"].value, 13770),
        }

        ws_w = wb["WEEKLY"]
        weekly = []
        for r in range(6, 10):
            wk = ws_w.cell(r, 2).value
            if wk is None:
                continue
            start_dt = ws_w.cell(r, 3).value
            end_dt = ws_w.cell(r, 4).value
            weekly.append({
                "week": wk,
                "tgl_mulai": start_dt.strftime("%d %b") if isinstance(start_dt, datetime) else str(start_dt or ""),
                "tgl_akhir": end_dt.strftime("%d %b") if isinstance(end_dt, datetime) else str(end_dt or ""),
                "plan_week": _num(ws_w.cell(r, 6).value, 0),
                "start_up": int(_num(ws_w.cell(r, 8).value, 0)),
                "running": int(_num(ws_w.cell(r, 9).value, 0)),
                "off": int(_num(ws_w.cell(r, 10).value, 0)),
            })

        ws_t = wb["TREND"]
        trend = []
        for r in range(6, 33):
            tgl = ws_t.cell(r, 2).value
            act = ws_t.cell(r, 8).value
            plan = ws_t.cell(r, 7).value
            if tgl is not None and (act is not None or plan is not None):
                trend.append({
                    "tgl": int(_num(tgl, r - 5)),
                    "plan": _num(plan, 0),
                    "actual": _num(act, 0) if act is not None else None,
                })

        chiefs = []
        for r in range(43, 48):
            chief_name = ws_d.cell(r, 2).value
            if chief_name is None:
                continue
            plan_b = _num(ws_d.cell(r, 4).value, 0)
            plan_m = _num(ws_d.cell(r, 5).value, 0)
            act_m = _num(ws_d.cell(r, 6).value, 0)
            var_m = _num(ws_d.cell(r, 7).value, act_m - plan_m)
            ach_raw = ws_d.cell(r, 8).value
            ach_m = _num(ach_raw, (act_m / plan_m) if plan_m > 0 else 0)
            chiefs.append({
                "chief": str(chief_name).strip(),
                "plan_bulan": plan_b,
                "plan_mtd": plan_m,
                "actual_mtd": act_m,
                "variance": var_m,
                "ach": ach_m,
                "remarks": str(ws_d.cell(r, 9).value or "").strip(),
            })

        lines = []
        for r in range(51, 75):
            line_code = ws_d.cell(r, 2).value
            sup = ws_d.cell(r, 3).value
            if line_code is None and sup is None:
                break
            if line_code is None:
                continue
            code_str = str(line_code).strip()
            if code_str.upper().startswith("TOTAL"):
                continue
            plan_b = _num(ws_d.cell(r, 4).value, 0)
            plan_m = _num(ws_d.cell(r, 5).value, 0)
            act_m = _num(ws_d.cell(r, 6).value, 0)
            var_m = _num(ws_d.cell(r, 7).value, act_m - plan_m)
            ach_raw = ws_d.cell(r, 8).value
            ach_m = _num(ach_raw, (act_m / plan_m) if plan_m > 0 else 0)
            lines.append({
                "line": code_str,
                "supervisor": str(sup or "-").strip(),
                "chief": str(sup or "-").strip(),
                "plan_bulan": plan_b,
                "plan_mtd": plan_m,
                "actual_mtd": act_m,
                "variance": var_m,
                "ach": ach_m,
                "remarks": str(ws_d.cell(r, 9).value or "").strip(),
            })

        if not lines and "PRODUCTIVITY" in wb.sheetnames:
            ws_p = wb["PRODUCTIVITY"]
            for r in range(11, 35):
                line_code = ws_p.cell(r, 2).value
                if line_code is None:
                    continue
                plan_m = _num(ws_p.cell(r, 6).value, 0)
                act_m = _num(ws_p.cell(r, 7).value, 0)
                lines.append({
                    "line": str(line_code).strip(),
                    "supervisor": str(ws_p.cell(r, 3).value or "-").strip(),
                    "chief": str(ws_p.cell(r, 3).value or "-").strip(),
                    "mp": int(_num(ws_p.cell(r, 4).value, 0)),
                    "plan_bulan": 0,
                    "plan_mtd": plan_m,
                    "actual_mtd": act_m,
                    "variance": act_m - plan_m,
                    "ach": (act_m / plan_m) if plan_m > 0 else 0,
                    "remarks": "",
                })

        return {"kpi": kpi, "weekly": weekly, "trend": trend, "chiefs": chiefs, "lines": lines}
    finally:
        wb.close()


def load_excel_import_inputs():
    """Read the full month belonging to the latest imported production date.

    Keep the imported month visible after the calendar rolls over. A newer
    month's upload automatically becomes the Dashboard's active month.
    """
    latest_rows = _supabase_rest(
        "daily_output_excel_imports",
        query="select=production_date&order=production_date.desc&limit=1",
    ) or []
    if not latest_rows or not latest_rows[0].get("production_date"):
        return []

    latest_date = datetime.strptime(str(latest_rows[0]["production_date"])[:10], "%Y-%m-%d").date()
    month_start = latest_date.replace(day=1)
    if latest_date.month == 12:
        next_month = latest_date.replace(year=latest_date.year + 1, month=1, day=1)
    else:
        next_month = latest_date.replace(month=latest_date.month + 1, day=1)
    month_end = next_month - timedelta(days=1)

    return _supabase_rest(
        "daily_output_excel_imports",
        query="select=production_date,line_code,plan_pcs,actual_pcs,updated_at&production_date=gte." + month_start.isoformat()
        + "&production_date=lte." + month_end.isoformat() + "&order=production_date.asc,line_code.asc",
    ) or []


def apply_daily_output_inputs(data):
    """Use Excel workbook imports as the only daily Plan/Actual source."""
    rows = load_excel_import_inputs()
    if not rows:
        return data

    line_totals = {}
    by_date = {}
    for row in rows:
        code = str(row.get("line_code") or "").strip().upper()
        plan = _num(row.get("plan_pcs"), 0)
        actual = _num(row.get("actual_pcs"), 0)
        totals = line_totals.setdefault(code, {"plan": 0.0, "actual": 0.0})
        totals["plan"] += plan
        totals["actual"] += actual

        production_date = str(row.get("production_date") or "")[:10]
        if len(production_date) == 10:
            daily = by_date.setdefault(production_date, {"plan": 0.0, "actual": 0.0})
            daily["plan"] += plan
            daily["actual"] += actual

    for line in data.get("lines", []):
        code = str(line.get("line") or "").strip().upper()
        totals = line_totals.get(code, {"plan": 0.0, "actual": 0.0})
        line["plan_mtd"] = totals["plan"]
        line["actual_mtd"] = totals["actual"]
        line["variance"] = totals["actual"] - totals["plan"]
        line["ach"] = totals["actual"] / totals["plan"] if totals["plan"] > 0 else 0

    data["kpi"]["plan_mtd"] = sum(x["plan"] for x in by_date.values())
    data["kpi"]["actual_mtd"] = sum(x["actual"] for x in by_date.values())
    data["kpi"]["net_var_mtd"] = data["kpi"]["actual_mtd"] - data["kpi"]["plan_mtd"]
    data["kpi"]["ach_mtd"] = data["kpi"]["actual_mtd"] / data["kpi"]["plan_mtd"] if data["kpi"]["plan_mtd"] > 0 else 0
    if by_date:
        first_date = datetime.strptime(min(by_date), "%Y-%m-%d").date()
        latest_date = datetime.strptime(max(by_date), "%Y-%m-%d").date()
        month_names = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")
        if first_date.month == latest_date.month and first_date.year == latest_date.year:
            data["kpi"]["periode_label"] = (
                f"{first_date.day:02d} – {latest_date.day:02d} "
                f"{month_names[latest_date.month - 1]} {latest_date.year}"
            )
        else:
            data["kpi"]["periode_label"] = (
                f"{first_date.day:02d} {month_names[first_date.month - 1]} – "
                f"{latest_date.day:02d} {month_names[latest_date.month - 1]} {latest_date.year}"
            )
        data["kpi"]["plan_per_day"] = by_date[max(by_date)]["plan"]
        data["kpi"]["act_per_day"] = by_date[max(by_date)]["actual"]

    trend_by_day = {int(x.get("tgl", 0)): x for x in data.setdefault("trend", [])}
    for production_date, totals in by_date.items():
        day = int(production_date[-2:])
        point = trend_by_day.get(day)
        if point:
            point["plan"] = totals["plan"]
            point["actual"] = totals["actual"]
        else:
            data["trend"].append({"tgl": day, "plan": totals["plan"], "actual": totals["actual"]})
    data["trend"].sort(key=lambda x: int(x.get("tgl", 0)))
    return data


def _excel_number(value, label):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValueError(f"{label}: nilai boolean tidak valid.")
    try:
        if isinstance(value, str):
            raw = value.strip().replace(" ", "").replace("\u00a0", "")
            if "," in raw and "." in raw:
                if raw.rfind(",") > raw.rfind("."):
                    raw = raw.replace(".", "").replace(",", ".")
                else:
                    raw = raw.replace(",", "")
            elif "," in raw:
                raw = raw.replace(",", ".")
            number = float(raw)
        else:
            number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label}: nilai '{value}' bukan angka.") from None
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{label}: angka harus valid dan tidak boleh negatif.")
    return number


def parse_daily_performance_workbook(file_obj):
    """Parse INPUT_PLAN and INPUT_ACTUAL without attempting to parse formula cells as user input."""
    try:
        wb = openpyxl.load_workbook(file_obj, data_only=True, read_only=True)
    except Exception:
        raise ValueError("File Excel tidak dapat dibaca. Pastikan formatnya .xlsx yang valid.") from None
    try:
        required = {"INPUT_PLAN", "INPUT_ACTUAL"}
        missing = required.difference(wb.sheetnames)
        if missing:
            raise ValueError("Sheet wajib tidak ditemukan: " + ", ".join(sorted(missing)))

        ws_plan = wb["INPUT_PLAN"]
        ws_actual = wb["INPUT_ACTUAL"]
        line_cols = []
        for col in range(5, 22):
            plan_line = str(ws_plan.cell(5, col).value or "").strip().upper()
            actual_line = str(ws_actual.cell(5, col).value or "").strip().upper()
            if not plan_line and not actual_line:
                continue
            if not plan_line or plan_line != actual_line:
                raise ValueError(f"Header line tidak sama pada kolom {col}.")
            line_cols.append((col, plan_line))
        if not line_cols:
            raise ValueError("Header line pada INPUT_PLAN / INPUT_ACTUAL tidak ditemukan.")

        parsed = []
        for row_idx in range(6, max(ws_plan.max_row, ws_actual.max_row) + 1):
            raw_date = ws_actual.cell(row_idx, 2).value
            if raw_date is None:
                continue
            if isinstance(raw_date, str) and raw_date.strip().upper() in {"TOTAL", "TOTAL MTD", "GRAND TOTAL"}:
                continue
            if isinstance(raw_date, datetime):
                production_date = raw_date.date().isoformat()
            else:
                try:
                    production_date = datetime.strptime(str(raw_date).strip()[:10], "%Y-%m-%d").date().isoformat()
                except ValueError:
                    raise ValueError(f"Baris {row_idx}: tanggal produksi tidak valid.") from None

            actual_values = []
            for col, code in line_cols:
                actual_values.append((col, code, ws_actual.cell(row_idx, col).value))
            has_actual = any(v is not None and (not isinstance(v, str) or v.strip()) for _, _, v in actual_values)
            if not has_actual:
                continue

            plan_date = ws_plan.cell(row_idx, 2).value
            if isinstance(plan_date, datetime):
                plan_date = plan_date.date().isoformat()
            elif plan_date is not None:
                plan_date = str(plan_date).strip()[:10]
            if plan_date and plan_date != production_date:
                raise ValueError(f"Baris {row_idx}: tanggal INPUT_PLAN dan INPUT_ACTUAL tidak sama.")

            for col, code, actual_raw in actual_values:
                plan_raw = ws_plan.cell(row_idx, col).value
                plan = _excel_number(plan_raw, f"INPUT_PLAN {production_date} Line {code}")
                actual = _excel_number(actual_raw, f"INPUT_ACTUAL {production_date} Line {code}")
                parsed.append({
                    "production_date": production_date,
                    "line_code": code,
                    "plan_pcs": plan or 0,
                    "actual_pcs": actual or 0,
                })
        if not parsed:
            raise ValueError("Tidak ditemukan baris actual yang sudah diinput pada INPUT_ACTUAL.")
        return parsed
    finally:
        wb.close()


def build_live_pulse_payload(tanggal: str | None = None):
    target_date = _normalize_date(tanggal)
    base = load_excel_dashboard()
    kpi = dict(base["kpi"])
    store = get_pulse_data(target_date)
    schedules = store.get("schedules", {})
    hourly = store.get("hourly", [])
    line_display_settings = _supabase_rest(
        "d2_skill_matrix_lines",
        query="select=line_code,show_on_monitoring&order=line_code.asc",
    ) or []

    latest_by_line = _latest_hourly_by_key(hourly)
    actual_by_line = dict(latest_by_line)

    # One daily plan per line: use the most recently updated shift record.
    latest_schedule_by_line = {}
    for s in schedules.values():
        code = str(s.get("line_code") or "").strip().upper()
        if not code:
            continue
        previous = latest_schedule_by_line.get(code)
        current_plan = _num(s.get("daily_plan"), 0)
        previous_plan = _num(previous.get("daily_plan"), 0) if previous else 0
        current_updated = str(s.get("updated_at") or "")
        previous_updated = str(previous.get("updated_at") or "") if previous else ""
        if (
            previous is None
            or (current_plan > 0 and previous_plan <= 0)
            or ((current_plan > 0) == (previous_plan > 0) and current_updated >= previous_updated)
        ):
            latest_schedule_by_line[code] = s

    kpi["plan_per_day"] = sum(_num(s.get("daily_plan"), 0) for s in latest_schedule_by_line.values())
    kpi["act_per_day"] = sum(actual_by_line.values())

    # Header period follows the selected/latest production input date.
    # Count only lines with a positive daily budget and working days in the
    # selected month (Monday-Saturday; Sunday is the regular weekly off day).
    target_dt = datetime.strptime(target_date, "%Y-%m-%d").date()
    month_names = (
        "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
        "Jul", "Agu", "Sep", "Okt", "Nov", "Des"
    )
    month_start = target_dt.replace(day=1)
    if target_dt.month == 12:
        next_month = target_dt.replace(year=target_dt.year + 1, month=1, day=1)
    else:
        next_month = target_dt.replace(month=target_dt.month + 1, day=1)
    month_end = next_month - timedelta(days=1)
    working_days = sum(
        1 for offset in range((month_end - month_start).days + 1)
        if (month_start + timedelta(days=offset)).weekday() != 6
    )
    budget_line_count = sum(
        1 for s in latest_schedule_by_line.values()
        if _num(s.get("daily_plan"), 0) > 0
    )
    kpi["periode_label"] = f"01 – {target_dt.day:02d} {month_names[target_dt.month - 1]} {target_dt.year}"
    kpi["no_of_line"] = budget_line_count
    kpi["hari_kerja"] = working_days

    by_code = {}
    for code, s in latest_schedule_by_line.items():
        by_code[code] = {
            "line": code,
            "chief": s.get("buyer_style") or s.get("shift") or "-",
            "supervisor": s.get("buyer_style") or s.get("shift") or "-",
            "plan_mtd": _num(s.get("daily_plan"), 0),
            "actual_mtd": actual_by_line.get(code, 0.0),
        }
    lines_from_db = list(by_code.values())

    hourly_variance = []
    for h in hourly[-10:]:
        plan_h = _num(h.get("work_plan"), 0)
        act_h = _num(h.get("actual_pcs"), 0)
        hourly_variance.append({
            "line": f"Line {h.get('line_code', '-')}",
            "shift": f"{h.get('shift', 'SHIFT')} · HOUR {h.get('jam_ke', '-')}",
            "plan": plan_h,
            "actual": act_h,
        })

    raw_updated = store.get("updated_at", "")
    return {
        "tanggal": target_date,
        "kpi": kpi,
        "chiefs": base["chiefs"],
        "lines": lines_from_db,
        "hourly_variance": hourly_variance,
        "schedules": list(schedules.values()),
        "hourly": hourly,
        "line_display_settings": line_display_settings,
        "updated_at": raw_updated,
        "updated_at_label": _format_updated_at(raw_updated),
    }


@app.route("/")
def index():
    return render_template("welcome.html")


@app.route("/dashboard")
def dashboard():
    data = load_excel_dashboard()
    # Apply the latest Excel-uploaded daily production records.
    try:
        data = apply_daily_output_inputs(data)
    except Exception:
        app.logger.exception("Unable to merge daily output inputs into dashboard")


    return render_template(
        "dashboard.html",
        kpi=data["kpi"],
        weekly=data["weekly"],
        trend=data["trend"],
        chiefs=data["chiefs"],
        lines=data["lines"],
        excel_updated_at=_get_excel_updated_at(),
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    email = ""
    next_param = request.args.get("next") or request.form.get("next")
    if request.method == "GET" and _is_safe_url(next_param):
        session["next_url"] = next_param

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        remember = request.form.get("remember") == "1"

        if not username or not password:
            flash("Username dan kata sandi wajib diisi.", "error")
            return render_template("login.html", username=username, next_url=next_param or "")

        try:
            login_email = _supabase_login_email(username)
            auth_user = _verify_supabase_password(login_email, password)
            access_token = auth_user.get("access_token")
            auth_identity = auth_user.get("user") or {}
            if not access_token or not auth_identity.get("id"):
                raise RuntimeError("Supabase did not return an authenticated user")

            profile = _get_supabase_profile_by_auth_user(auth_identity["id"], access_token)
            if not profile or not profile.get("username"):
                flash("Akun belum memiliki profil/username Dress 2. Hubungi Admin IE.", "error")
                return render_template("login.html", username=username, next_url=next_param or "")
        except RuntimeError as exc:
            if "status 400" in str(exc) or "status 401" in str(exc):
                flash("Username atau kata sandi salah.", "error")
            else:
                app.logger.warning("Supabase login unavailable: %s", str(exc))
                flash("Layanan login sedang tidak tersedia. Silakan coba kembali.", "error")
            return render_template("login.html", username=username, next_url=next_param or "")

        pending_next_url = session.get("next_url")
        session.clear()
        session.permanent = remember
        session["user_id"] = profile["id"]
        session["username"] = profile["username"]
        session["user_email"] = profile.get("email", login_email)
        session["user_role"] = profile["role"]
        session["supabase_access_token"] = access_token
        session["supabase_refresh_token"] = auth_user.get("refresh_token", "")

        next_url = next_param if _is_safe_url(next_param) else pending_next_url
        session.pop("next_url", None)
        if not _is_safe_url(next_url):
            next_url = url_for("admin_live_pulse" if profile["role"] == "admin" else "input_harian")

        flash(f"Login berhasil sebagai {username} ({profile['role']}).", "success")
        return redirect(next_url)

    return render_template("login.html", username="", next_url=next_param or "")


@app.route("/logout")
def logout():
    session.pop("user_email", None)
    session.pop("user_role", None)
    session.pop("user_id", None)
    session.pop("username", None)
    session.pop("supabase_access_token", None)
    session.pop("supabase_refresh_token", None)
    session.permanent = False
    flash("Sesi input telah ditutup.", "success")
    return redirect(url_for("dashboard"))


@app.route("/input-login")
def input_login():
    session.pop("user_email", None)
    session.pop("user_role", None)
    session.pop("user_id", None)
    session.pop("username", None)
    session["next_url"] = url_for("input_harian")
    flash("Silakan login terlebih dahulu untuk memasukkan data.", "error")
    return redirect(url_for("login", next=url_for("input_harian")))


@app.route("/admin-login")
def admin_login():
    session.pop("user_email", None)
    session.pop("user_role", None)
    session["next_url"] = url_for("admin_live_pulse")
    flash("Silakan login terlebih dahulu untuk mengakses Admin Live Pulse.", "error")
    return redirect(url_for("login", next=url_for("admin_live_pulse")))


@app.route("/beranda")
def beranda():
    return render_template("index.html", nama=session.get("username", "Pengunjung"))


@app.route("/kontak", methods=["GET", "POST"])
def kontak():
    if request.method == "POST":
        pesan = request.form.get("pesan", "").strip()
        if not pesan:
            flash("Pesan tidak boleh kosong.", "error")
            return redirect(url_for("kontak"))
        flash("Pesan berhasil dikirim.", "success")
        return redirect(url_for("dashboard"))
    return render_template("kontak.html")


@app.route("/input-harian", methods=["GET", "POST"])
@role_required("admin", "ie_input")
def input_harian():
    data = load_excel_dashboard()

    if request.method == "POST":
        uploaded = request.files.get("excel_file")
        try:
            if uploaded is None or not uploaded.filename:
                raise ValueError("Pilih file Excel (.xlsx) untuk di-upload.")
            if not uploaded.filename.lower().endswith(".xlsx"):
                raise ValueError("Pilih file Excel dengan format .xlsx.")
            user_id = session.get("user_id")
            if not user_id:
                raise RuntimeError("Sesi login tidak valid. Silakan login ulang.")
            import_rows = parse_daily_performance_workbook(uploaded.stream)
            uploaded_at = datetime.now(WIB).isoformat()
            payload = [{**row, "created_by": user_id, "updated_at": uploaded_at} for row in import_rows]
            _supabase_rest(
                "daily_output_excel_imports",
                method="POST",
                query="on_conflict=production_date,line_code",
                payload=payload,
                prefer="resolution=merge-duplicates,return=minimal",
            )
            dates = sorted({row["production_date"] for row in import_rows})
            flash(
                f"Upload berhasil: {len(import_rows)} data line dari {len(dates)} tanggal "
                f"({dates[0]} s.d. {dates[-1]}) telah diperbarui di dashboard.",
                "success",
            )
        except ValueError as exc:
            flash(str(exc), "error")
        except Exception as exc:
            app.logger.exception("Daily performance Excel import failed")
            flash(f"Upload Excel gagal disimpan: {exc}", "error")
        return redirect(url_for("input_harian"))

    return render_template(
        "input_harian.html",
        user_email=session.get("user_email"),
        excel_exists=os.path.exists(EXCEL_PATH),
        excel_last_updated=_get_excel_updated_at(),
    )

@app.route("/admin/live-pulse", methods=["GET", "POST"])
@role_required("admin")
def admin_live_pulse():
    if request.method == "POST":
        tanggal_str = _normalize_date(request.form.get("tanggal"))
        action = request.form.get("action", "").strip()
        if action == "add_line":
            code = request.form.get("new_line_code", "").strip().upper()
            if not code or len(code) > 12 or not code.replace("-", "").replace("_", "").isalnum():
                flash("Kode line tidak valid.", "error")
            else:
                try:
                    _supabase_rest("d2_skill_matrix_lines", "POST", "on_conflict=line_code",
                        [{"line_code": code, "is_active": True}], "resolution=merge-duplicates,return=minimal")
                    flash(f"Line {code} berhasil ditambahkan/diaktifkan.", "success")
                except Exception:
                    app.logger.exception("Monitoring line add failed")
                    flash(f"Gagal menambahkan Line {code}.", "error")
            return redirect(url_for("admin_live_pulse", date=tanggal_str))
        if action == "toggle_line":
            code = request.form.get("line_code", "").strip().upper()
            active = request.form.get("is_active") == "true"
            try:
                _supabase_rest("d2_skill_matrix_lines", "PATCH", "line_code=eq." + quote(code, safe=""),
                    {"is_active": active}, "return=minimal")
                flash(f"Line {code} {'diaktifkan' if active else 'dinonaktifkan'}.", "success")
            except Exception:
                app.logger.exception("Monitoring line status update failed")
                flash(f"Gagal mengubah Line {code}.", "error")
            return redirect(url_for("admin_live_pulse", date=tanggal_str))
        if action == "toggle_show_on_monitoring":
            code = request.form.get("line_code", "").strip().upper()
            show = request.form.get("show_on_monitoring") == "true"
            try:
                _supabase_rest(
                    "d2_skill_matrix_lines", "PATCH", "line_code=eq." + quote(code, safe=""),
                    {"show_on_monitoring": show}, "return=minimal"
                )
                flash(f"Line {code}: {'ditampilkan' if show else 'disembunyikan'} pada Monitoring.", "success")
            except Exception:
                app.logger.exception("Monitoring card visibility update failed")
                flash(f"Gagal mengubah tampilan Monitoring Line {code}.", "error")
            return redirect(url_for("admin_live_pulse", date=tanggal_str))

        line_code = request.form.get("line_code", "").strip().upper()
        buyer = request.form.get("buyer", "").strip()
        style = request.form.get("style", "").strip()
        buyer_style = " / ".join(part for part in (buyer, style) if part)
        daily_plan = _num(request.form.get("daily_plan"), 0)
        work_plan = _num(request.form.get("work_plan"), 0)
        working_min = int(_num(request.form.get("working_min"), 0))
        start_time = request.form.get("start_time", "07:00").strip() or "07:00"
        shift = request.form.get("shift", "MORNING").strip().upper()
        jam_ke = int(_num(request.form.get("jam_ke"), 1))
        actual_pcs = _num(request.form.get("actual_pcs"), 0)
        now_str = datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S")

        if not line_code:
            flash("Nama Line wajib diisi.", "error")
            return redirect(url_for("admin_live_pulse", date=tanggal_str))

        schedule_entry = {
            "tanggal": tanggal_str,
            "line_code": line_code,
            "buyer_style": buyer_style,
            "buyer": buyer,
            "style": style,
            "daily_plan": daily_plan,
            "work_plan": work_plan,
            "working_min": working_min,
            "start_time": start_time,
            "shift": shift,
            "updated_at": now_str,
        }
        hourly_entry = {
            "tanggal": tanggal_str,
            "line_code": line_code,
            "shift": shift,
            "jam_ke": jam_ke,
            "work_plan": work_plan,
            "actual_pcs": actual_pcs,
            "updated_at": now_str,
        }

        saved_db = _save_pulse_to_db(schedule_entry, hourly_entry)

        if saved_db:
            flash(f"Data Line {line_code} ({tanggal_str}, {shift}, Jam {jam_ke}) berhasil disimpan ke Supabase.", "success")
        else:
            flash("Gagal menyimpan ke Supabase. Data tidak disimpan; periksa koneksi dan izin akun.", "error")
        return redirect(url_for("admin_live_pulse", date=tanggal_str))

    selected_date = _normalize_date(request.args.get("date"))
    store = get_pulse_data(selected_date)
    line_master_all = _supabase_rest("d2_skill_matrix_lines", query="select=line_code,is_active,show_on_monitoring&order=line_code.asc") or []
    line_sort_key = lambda value: (
        int("".join(ch for ch in str(value) if ch.isdigit()) or 0),
        "".join(ch for ch in str(value) if ch.isalpha()),
    )
    line_master_all.sort(key=lambda row: line_sort_key(row.get("line_code") or ""))
    line_slots = [str(row.get("line_code") or "").strip().upper() for row in line_master_all if row.get("is_active")]
    if not line_slots:
        line_slots = ["1", "2", "3A", "3B", "4A", "4B", "5", "8A", "8B", "9A", "9B", "11A", "11B", "12A", "12B", "13A", "13B"]
    previous_date = (datetime.strptime(selected_date, "%Y-%m-%d").date() - timedelta(days=1)).isoformat()
    previous_store = get_pulse_data(previous_date)
    previous_schedules = list(previous_store.get("schedules", {}).values())

    hourly_list = store.get("hourly", [])
    latest_hourly_totals = _latest_hourly_by_key(hourly_list)
    max_jam_by_line = {}
    for h in hourly_list:
        code = str(h.get("line_code") or "").strip().upper()
        jk = int(_num(h.get("jam_ke"), 0))
        if code and jk > max_jam_by_line.get(code, 0):
            max_jam_by_line[code] = jk

    next_jam_map = {code: jk + 1 for code, jk in max_jam_by_line.items()}
    raw_updated = store.get("updated_at", "")

    return render_template(
        "admin_live_pulse.html",
        today=_format_date_label(selected_date),
        today_iso=selected_date,
        schedules=list(store.get("schedules", {}).values()),
        hourly=hourly_list,
        hourly_totals=latest_hourly_totals,
        latest_hourly_totals=latest_hourly_totals,
        next_jam_map=next_jam_map,
        line_slots=line_slots,
        line_master_all=line_master_all,
        previous_schedules=previous_schedules,
        updated_at=raw_updated,
        updated_at_label=_format_updated_at(raw_updated),
    )


@app.get("/api/live-pulse")
def api_live_pulse():
    selected_date = _normalize_date(request.args.get("date"))
    payload = build_live_pulse_payload(selected_date)
    return jsonify({
        "tanggal": selected_date,
        "kpi": {
            "plan_per_day": payload["kpi"].get("plan_per_day", 0),
            "act_per_day": payload["kpi"].get("act_per_day", 0),
            "updated_at": payload["updated_at"],
        },
        "schedules": payload["schedules"],
        "hourly": payload["hourly"],
        "hourly_variance": payload["hourly_variance"],
        "line_display_settings": payload.get("line_display_settings", []),
        "updated_at": payload["updated_at"],
        "updated_at_label": payload["updated_at_label"],
        "excel_updated_at": _get_excel_updated_at(),
    })


@app.route("/live-pulse")
def live_pulse():
    selected_date = _normalize_date(request.args.get("date"))
    payload = build_live_pulse_payload(selected_date)
    return render_template(
        "live_pulse.html",
        kpi=payload["kpi"],
        chiefs=payload["chiefs"],
        lines=payload["lines"],
        hourly_variance=payload["hourly_variance"],
        updated_at=payload["updated_at"],
        updated_at_label=payload["updated_at_label"],
        excel_updated_at=_get_excel_updated_at(),
        line_display_settings=payload.get("line_display_settings", []),
        line_slots=[
            str(row.get("line_code") or "").strip().upper()
            for row in payload.get("line_display_settings", [])
            if row.get("show_on_monitoring", True)
        ],
    )


# ________________Weekly-shipment_________________

@app.route("/weekly-shipment")
def weekly_shipment():
    return render_template("weekly_shipment.html", can_edit=False, start_input=False)


@app.route("/admin-finishing-login")
def admin_finishing_login():
    # Always require a fresh login when entering Admin Finishing,
    # matching the Admin Monitoring access flow.
    session.clear()
    return redirect(url_for("login", next=url_for("admin_finishing")))


@app.route("/admin-finishing")
@role_required("admin")
def admin_finishing():
    return render_template("weekly_shipment.html", can_edit=True, start_input=True)


@app.route("/api/weekly-shipment", methods=["GET"])
def api_weekly_shipment_get():
    try:
        rows = _supabase_rest("weekly_shipment_data", query="select=*&order=week_no.asc") or []
        stg_rows = _supabase_rest("weekly_shipment_settings", query="select=*&id=eq.1&limit=1") or []
        if len(rows) != 5 or len(stg_rows) != 1:
            return jsonify({"ok": False, "error": "Data Weekly Shipment di database belum lengkap. Dummy data tidak ditampilkan."}), 503
        if [int(r.get("week_no", 0)) for r in rows] != [1, 2, 3, 4, 5]:
            return jsonify({"ok": False, "error": "Urutan data W1-W5 di database tidak valid."}), 503
        stg = stg_rows[0]
        w = [{"sew":[r.get("sew_plan",0),r.get("sew_actual",0)],"tra":[r.get("tra_plan",0),r.get("tra_actual",0)],
              "pol":[r.get("pol_plan",0),r.get("pol_actual",0)],"shp":[r.get("shp_plan",0),r.get("shp_actual",0)]} for r in rows]
        return jsonify({"ok": True, "w":w,"lim":[stg.get("lim_sew_tra"),stg.get("lim_tra_pol"),stg.get("lim_pol_shp")],
                        "upd":stg.get("upd_label","-")})
    except Exception:
        app.logger.exception("Weekly shipment load failed")
        return jsonify({"ok": False, "error": "Gagal membaca data Weekly Shipment dari database."}), 503


@app.route("/api/weekly-shipment", methods=["POST"])
@role_required("admin")
def api_weekly_shipment_save():
    try:
        data = request.get_json(force=True) or {}
        weeks = data.get("w")
        lim = data.get("lim")
        if not isinstance(weeks, list) or len(weeks) != 5:
            return jsonify({"ok": False, "error": "Input wajib berisi tepat 5 minggu (W1–W5)."}), 400
        if not isinstance(lim, list) or len(lim) != 3:
            return jsonify({"ok": False, "error": "Tiga batas maksimum WIP wajib diisi."}), 400

        def valid_number(value, label):
            if value is None or str(value).strip() == "":
                raise ValueError(f"{label} wajib diisi.")
            number = float(str(value).replace(",", "."))
            if not math.isfinite(number) or number < 0:
                raise ValueError(f"{label} harus angka valid dan tidak boleh negatif.")
            return number

        rows = []
        for idx, row in enumerate(weeks, start=1):
            if not isinstance(row, dict):
                return jsonify({"ok": False, "error": f"Format W{idx} tidak valid."}), 400
            vals = {}
            for stage in ("sew", "tra", "pol", "shp"):
                pair = row.get(stage)
                if not isinstance(pair, list) or len(pair) != 2:
                    return jsonify({"ok": False, "error": f"Plan dan Actual {stage.upper()} W{idx} wajib diisi."}), 400
                vals[f"{stage}_plan"] = valid_number(pair[0], f"{stage.upper()} Plan W{idx}")
                vals[f"{stage}_actual"] = valid_number(pair[1], f"{stage.upper()} Actual W{idx}")
            rows.append({"week_no": idx, **vals})

        limits = [valid_number(v, f"Batas WIP {i+1}") for i, v in enumerate(lim)]
        upd = str(data.get("upd") or datetime.now(WIB).strftime("%d %b %Y %H:%M"))[:100]
        # Save all 5 weeks and the WIP settings in one PostgreSQL transaction.
        result = _supabase_rest(
            "rpc/save_weekly_shipment", "POST",
            payload={"payload": {**data, "upd": upd}},
        )
        if not isinstance(result, dict) or not result.get("ok"):
            raise RuntimeError("Database did not confirm the weekly shipment save.")

        # Read-after-write verification: never report success until every row
        # and the settings record can be read back with the submitted values.
        saved_rows = _supabase_rest(
            "weekly_shipment_data",
            query="select=week_no,sew_plan,sew_actual,tra_plan,tra_actual,pol_plan,pol_actual,shp_plan,shp_actual&order=week_no.asc",
        ) or []
        saved_settings = _supabase_rest(
            "weekly_shipment_settings",
            query="select=lim_sew_tra,lim_tra_pol,lim_pol_shp,upd_label&id=eq.1&limit=1",
        ) or []
        if len(saved_rows) != 5 or len(saved_settings) != 1:
            raise RuntimeError("Save verification failed: database returned incomplete records.")
        for idx, saved_row in enumerate(saved_rows):
            expected = rows[idx]
            if int(saved_row.get("week_no", 0)) != idx + 1 or any(
                float(saved_row.get(key, -1)) != float(expected[key])
                for key in expected if key != "week_no"
            ):
                raise RuntimeError(f"Save verification failed for W{idx + 1}.")
        saved_setting = saved_settings[0]
        if (
            int(saved_setting.get("lim_sew_tra", -1)) != int(limits[0])
            or int(saved_setting.get("lim_tra_pol", -1)) != int(limits[1])
            or int(saved_setting.get("lim_pol_shp", -1)) != int(limits[2])
            or saved_setting.get("upd_label") != upd
        ):
            raise RuntimeError("Save verification failed for WIP settings.")
        return jsonify({"ok": True, "upd": upd, "verified": True})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception:
        app.logger.exception("Weekly shipment manual save failed")
        return jsonify({"ok": False, "error": "Gagal menyimpan data ke database. Periksa sesi login dan koneksi."}), 500




# ---------------- Projection ----------------

@app.route("/projection")
def projection():
    return render_template("projection.html")


# ---------------- Skill Matrix ----------------

@app.route("/ie-d2-login")
def ie_d2_login():
    # IE D2 always starts from a fresh login session.
    session.clear()
    return redirect(url_for("login", next=url_for("skill_matrix_input")))


@app.route("/skill-matrix")
def skill_matrix():
    try:
        lines = _supabase_rest(
            "d2_skill_matrix_lines",
            query="select=line_code,is_active&is_active=eq.true&order=line_code.asc",
        ) or []
        lines = sorted(
            lines,
            key=lambda row: (
                int("".join(ch for ch in str(row.get("line_code") or "") if ch.isdigit()) or 0),
                "".join(ch for ch in str(row.get("line_code") or "") if ch.isalpha()),
            ),
        )
        operators = _supabase_rest(
            "d2_skill_matrix_public",
            query="select=id,name,process,smv,line_code,grade",
        ) or []
    except Exception:
        app.logger.exception("Skill Matrix load failed")
        flash("Data Skill Matrix belum dapat dimuat. Silakan refresh.", "error")
        lines, operators = [], []

    selected_line = request.args.get("line", "ALL").strip().upper() or "ALL"
    search_name = request.args.get("q", "").strip()
    total = len(operators)
    grade_counts = {
        grade: sum(1 for row in operators if row.get("grade") == grade)
        for grade in ("A", "B", "C")
    }
    visible = operators
    if selected_line != "ALL":
        visible = [row for row in visible if str(row.get("line_code") or "").upper() == selected_line]
    if search_name:
        needle = search_name.casefold()
        visible = [row for row in visible if needle in str(row.get("name") or "").casefold()]

    grade_order = {"A": 0, "B": 1, "C": 2}
    visible.sort(
        key=lambda row: (
            grade_order.get(str(row.get("grade") or "").upper(), 3),
            -float(row.get("smv") or 0),
            str(row.get("name") or "").casefold(),
        )
    )

    return render_template(
        "skill_matrix.html",
        lines=lines,
        operators=visible,
        total=total,
        grade_counts=grade_counts,
        selected_line=selected_line,
        search_name=search_name,
        can_manage=session.get("user_role") == "admin",
    )


@app.route("/api/skill-matrix-data")
def skill_matrix_data():
    """Lightweight public directory feed; the public view excludes operator NIK."""
    try:
        operators = _supabase_rest(
            "d2_skill_matrix_public",
            query="select=id,name,process,smv,line_code,grade",
        ) or []
        grade_order = {"A": 0, "B": 1, "C": 2}
        operators.sort(
            key=lambda row: (
                grade_order.get(str(row.get("grade") or "").upper(), 3),
                -float(row.get("smv") or 0),
                str(row.get("name") or "").casefold(),
            )
        )
        return jsonify({"success": True, "operators": operators})
    except Exception:
        app.logger.exception("Skill Matrix live data request failed")
        return jsonify({"success": False, "message": "Data belum dapat diperbarui."}), 503


@app.route("/skill-matrix/input", methods=["GET", "POST"])
@role_required("admin")
def skill_matrix_input():
    if request.method == "POST":
        action = request.form.get("action", "add_operator")
        try:
            if action == "add_line":
                line_code = request.form.get("line_code", "").strip().upper()
                if not line_code or len(line_code) > 20:
                    raise ValueError("Nama line wajib diisi (maksimal 20 karakter).")
                _supabase_rest(
                    "d2_skill_matrix_lines",
                    "POST",
                    "on_conflict=line_code",
                    [{"line_code": line_code, "is_active": True}],
                    "resolution=merge-duplicates,return=minimal",
                )
                flash(f"Line {line_code} berhasil ditambahkan/diaktifkan.", "success")
            elif action == "toggle_line":
                line_code = request.form.get("line_code", "").strip().upper()
                active = request.form.get("is_active") == "true"
                if not line_code:
                    raise ValueError("Line tidak valid.")
                _supabase_rest(
                    "d2_skill_matrix_lines",
                    "PATCH",
                    "line_code=eq." + quote(line_code, safe=""),
                    {"is_active": active},
                    "return=minimal",
                )
                flash(f"Status Line {line_code} berhasil diperbarui.", "success")
            else:
                name = request.form.get("name", "").strip()
                nik = request.form.get("nik", "").strip()
                process = request.form.get("process", "").strip()
                line_code = request.form.get("line_code", "").strip().upper()
                raw_smv = request.form.get("smv", "").strip().replace(",", ".")
                if not all((name, nik, process, line_code, raw_smv)):
                    raise ValueError("Nama, NIK, Proses, Line, dan SMV wajib diisi.")
                smv = float(raw_smv)
                if not math.isfinite(smv) or smv <= 0:
                    raise ValueError("SMV harus berupa angka lebih besar dari 0.")
                active_lines = _supabase_rest(
                    "d2_skill_matrix_lines",
                    query="select=line_code&line_code=eq." + quote(line_code, safe="") + "&is_active=eq.true&limit=1",
                ) or []
                if not active_lines:
                    raise ValueError("Line tidak ditemukan atau sedang nonaktif.")

                values = {
                    "name": name,
                    "nik": nik,
                    "process": process,
                    "smv": round(smv, 3),
                    "line_code": line_code,
                    "updated_at": datetime.now(WIB).isoformat(),
                }
                if action == "edit_operator":
                    operator_id = request.form.get("operator_id", "").strip()
                    if not operator_id:
                        raise ValueError("ID operator tidak valid.")
                    existing = _supabase_rest(
                        "d2_skill_matrix_operators",
                        query="select=id&id=eq." + quote(operator_id, safe="") + "&limit=1",
                    ) or []
                    if not existing:
                        raise ValueError("Data operator tidak ditemukan. Muat ulang halaman.")
                    _supabase_rest(
                        "d2_skill_matrix_operators",
                        "PATCH",
                        "id=eq." + quote(operator_id, safe=""),
                        values,
                        "return=minimal",
                    )
                    grade = "A" if smv > 1 else ("B" if smv >= 0.6 else "C")
                    flash(f"Data operator {name} berhasil diperbarui. Grade {grade}.", "success")
                else:
                    values["created_by"] = session.get("user_id")
                    _supabase_rest(
                        "d2_skill_matrix_operators",
                        "POST",
                        payload=[values],
                        prefer="return=minimal",
                    )
                    grade = "A" if smv > 1 else ("B" if smv >= 0.6 else "C")
                    flash(f"Operator {name} berhasil disimpan sebagai Grade {grade}.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
        except Exception as exc:
            app.logger.exception("Skill Matrix save failed")
            message = str(exc)
            if "409" in message or "duplicate" in message.lower() or "23505" in message:
                message = "NIK sudah terdaftar pada operator lain. Periksa kembali NIK."
            flash(f"Gagal menyimpan data: {message}", "error")
        return redirect(url_for("skill_matrix_input"))

    lines = _supabase_rest(
        "d2_skill_matrix_lines",
        query="select=line_code,is_active&order=line_code.asc",
    ) or []
    lines = sorted(
        lines,
        key=lambda row: (
            int("".join(ch for ch in str(row.get("line_code") or "") if ch.isdigit()) or 0),
            "".join(ch for ch in str(row.get("line_code") or "") if ch.isalpha()),
        ),
    )

    operators = _supabase_rest(
        "d2_skill_matrix_operators",
        query="select=id,name,nik,process,smv,line_code&order=name.asc",
    ) or []
    edit_id = request.args.get("edit", "").strip()
    edit_operator = next(
        (row for row in operators if str(row.get("id") or "") == edit_id),
        None,
    ) if edit_id else None
    if edit_id and not edit_operator:
        flash("Data operator yang akan diedit tidak ditemukan.", "error")

    return render_template(
        "skill_matrix_input.html",
        lines=lines,
        operators=operators,
        edit_operator=edit_operator,
    )


if __name__ == "__main__":
    app.run(debug=True)