from calendar import monthrange
from datetime import date, datetime

from flask import jsonify, render_template, request

from app import _num, _supabase_rest


def _parse_month(raw):
    try:
        parsed = datetime.strptime((raw or "")[:7], "%Y-%m")
        return parsed.year, parsed.month
    except (TypeError, ValueError):
        today = date.today()
        return today.year, today.month


def _weekly_payload(raw_month=None):
    year, month = _parse_month(raw_month)
    first = date(year, month, 1)
    last_day = monthrange(year, month)[1]
    last = date(year, month, last_day)
    rows = _supabase_rest(
        "daily_output_excel_imports",
        query=(
            "select=production_date,line_code,plan_pcs,actual_pcs,updated_at"
            f"&production_date=gte.{first.isoformat()}"
            f"&production_date=lte.{last.isoformat()}"
            "&order=production_date.asc,line_code.asc"
        ),
    ) or []

    first_weekday = first.weekday()  # Monday = 0; Sunday is a non-production day.
    week_count = ((last_day + first_weekday - 1) // 7) + 1
    weeks = []
    for week_no in range(1, week_count + 1):
        start_day = 1 if week_no == 1 else 1 + (week_no - 1) * 7 - first_weekday
        end_day = min(last_day, start_day + (5 if week_no > 1 or first_weekday < 6 else 0))
        if week_no == 1:
            end_day = min(last_day, 6 - first_weekday)
        start_date = date(year, month, start_day)
        end_date = date(year, month, max(start_day, end_day))
        weeks.append({
            "week": week_no,
            "start": start_date.isoformat(),
            "end": end_date.isoformat(),
            "label": f"{start_date.day:02d}–{end_date.day:02d} {start_date.strftime('%b')}",
            "plan": 0.0,
            "actual": 0.0,
            "rows": 0,
        })

    for row in rows:
        raw_date = str(row.get("production_date") or "")[:10]
        try:
            production_date = date.fromisoformat(raw_date)
        except ValueError:
            continue
        if production_date.year != year or production_date.month != month:
            continue
        week_no = ((production_date.day + first_weekday - 1) // 7) + 1
        if week_no < 1 or week_no > len(weeks):
            continue
        item = weeks[week_no - 1]
        item["plan"] += _num(row.get("plan_pcs"), 0)
        item["actual"] += _num(row.get("actual_pcs"), 0)
        item["rows"] += 1

    for item in weeks:
        item["variance"] = item["actual"] - item["plan"]
        item["achievement"] = item["actual"] / item["plan"] if item["plan"] > 0 else None

    total_plan = sum(item["plan"] for item in weeks)
    total_actual = sum(item["actual"] for item in weeks)
    latest_updates = [str(row.get("updated_at") or "") for row in rows if row.get("updated_at")]
    return {
        "month": f"{year:04d}-{month:02d}",
        "month_label": first.strftime("%B %Y"),
        "weeks": weeks,
        "kpi": {
            "plan": total_plan,
            "actual": total_actual,
            "variance": total_actual - total_plan,
            "achievement": total_actual / total_plan if total_plan > 0 else None,
        },
        "source_rows": len(rows),
        "updated_at": max(latest_updates) if latest_updates else None,
        "source": "Excel Sewing Dashboard Input",
    }


def register_weekly_performance(app):
    @app.get("/weekly-performance")
    def weekly_performance():
        month = request.args.get("month")
        return render_template("weekly_performance.html", selected_month=(month or date.today().strftime("%Y-%m")))

    @app.get("/api/weekly-performance")
    def api_weekly_performance():
        try:
            return jsonify(_weekly_payload(request.args.get("month")))
        except Exception:
            app.logger.exception("Weekly performance data load failed")
            return jsonify({"ok": False, "error": "Weekly Performance data could not be loaded."}), 500
