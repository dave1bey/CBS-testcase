from datetime import timedelta
import math

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

# Authentic Dark CBE Corporate Purple & CBE Metallic Gold chart palette
CBE_PALETTE = [
    "#531459",  # Dark CBE Purple
    "#c59b27",  # CBE Gold
    "#3b0b40",  # Deep Plum Purple
    "#d4af37",  # Metallic Gold
    "#6c1e73",  # Royal CBE Purple
    "#a16207",  # Burnished Gold
    "#8c3b94",  # Orchid Plum
    "#240528",  # Midnight CBE Plum
]

RISK_COLORS = {
    "critical": "#991b1b",
    "high": "#c59b27",
    "medium": "#531459",
    "low": "#8c3b94",
}

APPROVAL_COLORS = {
    "approved": "#531459",
    "in_review": "#c59b27",
    "draft": "#7b2582",
    "rejected": "#be123c",
    "deprecated": "#9ca3af",
}

EXEC_COLORS = {
    "PASSED": "#531459",
    "WAIVED": "#c59b27",
    "RUNNING": "#6c1e73",
    "IDLE": "#8c3b94",
    "PAUSED": "#a16207",
    "BLOCKED": "#d4af37",
    "FAILED": "#be123c",
    "ERROR": "#991b1b",
}

RESULT_COLORS = {
    "Pass": "#15803d",
    "Fail": "#b91c1c",
    "Deferred": "#c59b27",
    "Pending": "#6b7280",
}

DEPARTMENT_COLORS = {
    "retail_banking": "#531459",
    "finance_treasury": "#c59b27",
    "credit": "#3b0b40",
    "international_banking": "#a16207",
}


def build_bar_items(items, palette=None, color_map=None):
    """Normalize (label, count, optional raw_key) items into bar chart data."""
    colors = palette or CBE_PALETTE
    total = sum(item["count"] for item in items)
    max_count = max((item["count"] for item in items), default=0)

    result = []
    for idx, item in enumerate(items):
        count = item["count"]
        raw_key = item.get("key")
        color = item.get("color")
        if not color and color_map and raw_key in color_map:
            color = color_map[raw_key]
        if not color:
            color = colors[idx % len(colors)]

        pct = round((count / total) * 100, 1) if total else 0.0
        rel_pct = round((count / max_count) * 100, 1) if max_count else 0.0
        result.append(
            {
                "label": item["label"],
                "count": count,
                "pct": pct,
                "rel_pct": max(rel_pct, 4.0) if count > 0 else 0.0,
                "color": color,
            }
        )
    return result


def build_donut_chart(items, palette=None, color_map=None):
    """Build SVG stroke-dasharray / stroke-dashoffset segments for a 100-unit ring."""
    normalized = build_bar_items(items, palette=palette, color_map=color_map)
    total = sum(x["count"] for x in normalized)

    # SVG circle with r=42 -> circumference ~= 263.89
    circumference = 263.89378
    offset = 0.0
    segments = []
    for item in normalized:
        if total <= 0 or item["count"] <= 0:
            continue
        frac = item["count"] / total
        seg_len = frac * circumference
        segments.append(
            {
                "label": item["label"],
                "count": item["count"],
                "pct": item["pct"],
                "color": item["color"],
                "dash_array": f"{seg_len:.2f} {circumference:.2f}",
                "dash_offset": f"{-offset:.2f}",
            }
        )
        offset += seg_len

    return {
        "total": total,
        "segments": segments,
        "items": normalized,
    }


def build_trend_chart(points):
    """Build SVG polyline + vertical bar points from [{label, count}] chronological list."""
    max_val = max((p["count"] for p in points), default=0)
    count_n = len(points)
    if count_n == 0:
        return {"points": [], "polyline": "", "area_points": "", "max_val": 0}

    width = 560
    height = 140
    pad_x = 24
    pad_top = 16
    pad_bottom = 20
    usable_w = width - (pad_x * 2)
    usable_h = height - pad_top - pad_bottom

    coords = []
    out_points = []
    for idx, p in enumerate(points):
        x = pad_x + (usable_w * idx / max(count_n - 1, 1)) if count_n > 1 else width / 2
        ratio = (p["count"] / max_val) if max_val else 0
        y = pad_top + usable_h * (1 - ratio)
        coords.append(f"{x:.1f},{y:.1f}")
        out_points.append(
            {
                "label": p["label"],
                "count": p["count"],
                "x": round(x, 1),
                "y": round(y, 1),
                "bar_h": round(ratio * 100, 1),
            }
        )

    baseline_y = pad_top + usable_h
    first_x = out_points[0]["x"]
    last_x = out_points[-1]["x"]
    area_coords = [f"{first_x},{baseline_y}"] + coords + [f"{last_x},{baseline_y}"]

    return {
        "points": out_points,
        "polyline": " ".join(coords),
        "area_points": " ".join(area_coords),
        "max_val": max_val,
    }


def _group_counts(qs, field, label_map=None, fallback="Unassigned"):
    rows = qs.values(field).annotate(count=Count("pk")).order_by("-count")
    items = []
    for row in rows:
        raw_val = row[field]
        label = label_map.get(raw_val, raw_val) if label_map else raw_val
        items.append(
            {
                "key": raw_val,
                "label": str(label) if label else fallback,
                "count": row["count"],
            }
        )
    return items


def build_inventory_chart_context(cases_qs):
    """Compute unified CBE-colored bar, donut, trend, and executive matrix charts."""
    from tcms.bugs.models import Bug
    from tcms.testcases.models import TestCase
    from tcms.testplans.models import TestPlan
    from tcms.testruns.models import TestExecution, TestRun

    # Single-pass conditional aggregate for all TestCase KPIs & severity buckets
    case_agg = cases_qs.aggregate(
        total=Count("pk"),
        approved=Count("pk", filter=Q(approval_status="approved")),
        regulatory=Count("pk", filter=Q(is_regulatory=True)),
        automated=Count("pk", filter=Q(is_automated=True)),
        critical_high=Count("pk", filter=Q(risk_level__in=["critical", "high"])),
        res_pass=Count("pk", filter=Q(test_result="pass")),
        res_fail=Count("pk", filter=Q(test_result="fail")),
        res_deferred=Count("pk", filter=Q(test_result="deferred")),
        res_pending=Count("pk", filter=Q(test_result="pending") | Q(test_result="")),
        sev_critical=Count("pk", filter=Q(risk_level="critical")),
        sev_high=Count("pk", filter=Q(risk_level="high")),
        sev_medium=Count("pk", filter=Q(risk_level="medium")),
        sev_low=Count("pk", filter=Q(risk_level="low")),
    )
    total_cases = case_agg["total"] or 0
    approved_cases = case_agg["approved"] or 0
    regulatory_cases = case_agg["regulatory"] or 0
    automated_cases = case_agg["automated"] or 0
    critical_high_cases = case_agg["critical_high"] or 0

    result_pass = case_agg["res_pass"] or 0
    result_fail = case_agg["res_fail"] or 0
    result_deferred = case_agg["res_deferred"] or 0
    result_pending = case_agg["res_pending"] or 0
    test_result_pass_pct = round((result_pass / total_cases) * 100, 1) if total_cases else 0.0

    bug_agg = Bug.objects.aggregate(
        total=Count("pk"),
        open_cnt=Count("pk", filter=Q(status=True)),
    )
    open_defects_count = bug_agg["open_cnt"] or 0
    total_defects_count = bug_agg["total"] or 0

    executions_qs = TestExecution.objects.filter(case__in=cases_qs)
    exec_agg = executions_qs.aggregate(
        total=Count("pk"),
        passed=Count("pk", filter=Q(status__weight__gt=0)),
    )
    total_execs = exec_agg["total"] or 0
    passed_execs = exec_agg["passed"] or 0
    pass_rate = round((passed_execs / total_execs) * 100, 1) if total_execs else 0.0

    # 1. Total Test Cases + UAT 1 / UAT 2 / UAT 3 / SIT Passed / Failed / Idle (Not Tested)
    case_idle_count = max(total_cases - result_pass - result_fail, 0)
    uat_sit_rows = [
        {
            "key": "total_cases",
            "label": "Total Test Cases",
            "passed": result_pass,
            "failed": result_fail,
            "idle": case_idle_count,
            "total": total_cases,
        }
    ]
    phase_rows_raw = list(
        executions_qs.values("run__execution_phase").annotate(
            total=Count("pk"),
            passed=Count("pk", filter=Q(status__weight__gt=0)),
            failed=Count("pk", filter=Q(status__weight__lt=0)),
            idle=Count("pk", filter=Q(status__weight=0)),
        )
    )
    phase_bucket_stats = {}
    sit_all_tot = sit_all_pass = sit_all_fail = sit_all_idle = 0
    for prow in phase_rows_raw:
        pname = (prow["run__execution_phase"] or "").strip().upper()
        p_tot = prow["total"] or 0
        p_pass = prow["passed"] or 0
        p_fail = prow["failed"] or 0
        p_idle = prow["idle"] or 0
        if pname:
            cur = phase_bucket_stats.setdefault(pname, [0, 0, 0, 0])
            cur[0] += p_pass
            cur[1] += p_fail
            cur[2] += p_idle
            cur[3] += p_tot
        if pname.startswith("SIT"):
            sit_all_pass += p_pass
            sit_all_fail += p_fail
            sit_all_idle += p_idle
            sit_all_tot += p_tot

    for p_key, p_label in (
        ("UAT 1", "UAT 1"),
        ("UAT 2", "UAT 2"),
        ("UAT 3", "UAT 3"),
        ("SIT", "SIT (All)"),
        ("SIT 1", "SIT 1"),
        ("SIT 2", "SIT 2"),
        ("SIT 3", "SIT 3"),
    ):
        if p_key == "SIT":
            p_pass, p_fail, p_idle, p_tot = sit_all_pass, sit_all_fail, sit_all_idle, sit_all_tot
        else:
            p_pass, p_fail, p_idle, p_tot = phase_bucket_stats.get(p_key, [0, 0, 0, 0])
        uat_sit_rows.append(
            {
                "key": p_key,
                "label": p_label,
                "passed": p_pass,
                "failed": p_fail,
                "idle": p_idle,
                "total": p_tot,
            }
        )

    max_uat_sit_val = max(
        [max(r["passed"], r["failed"], r["idle"]) for r in uat_sit_rows] + [1]
    )
    short_labels = {
        "total_cases": "Total",
        "UAT 1": "UAT 1",
        "UAT 2": "UAT 2",
        "UAT 3": "UAT 3",
        "SIT": "SIT All",
        "SIT 1": "SIT 1",
        "SIT 2": "SIT 2",
        "SIT 3": "SIT 3",
    }
    for r in uat_sit_rows:
        tot = r["total"]
        r["short_label"] = short_labels.get(r["key"], r["label"])
        r["pass_pct"] = round((r["passed"] / tot) * 100, 1) if tot else 0.0
        r["fail_pct"] = round((r["failed"] / tot) * 100, 1) if tot else 0.0
        r["idle_pct"] = round((r["idle"] / tot) * 100, 1) if tot else 0.0
        r["pass_bar_h"] = round((r["passed"] / max_uat_sit_val) * 100, 1) if r["passed"] else 0.0
        r["fail_bar_h"] = round((r["failed"] / max_uat_sit_val) * 100, 1) if r["failed"] else 0.0
        r["idle_bar_h"] = round((r["idle"] / max_uat_sit_val) * 100, 1) if r["idle"] else 0.0
        # 3-segment radial ring geometry (pathLength=100)
        p_arc = round((r["passed"] / tot) * 100, 1) if tot else 0.0
        f_arc = round((r["failed"] / tot) * 100, 1) if tot else 0.0
        i_arc = round(max(100.0 - p_arc - f_arc, 0.0), 1) if tot and r["idle"] else 0.0
        r["ring_pass_arc"] = p_arc
        r["ring_fail_arc"] = f_arc
        r["ring_fail_offset"] = round(-p_arc, 1)
        r["ring_idle_arc"] = i_arc
        r["ring_idle_offset"] = round(-(p_arc + f_arc), 1)

    wave_w, wave_h = 680, 210
    w_pad_x, w_pad_top, w_pad_bot = 46, 26, 38
    w_usable_w = wave_w - w_pad_x * 2
    w_usable_h = wave_h - w_pad_top - w_pad_bot
    w_base_y = w_pad_top + w_usable_h
    w_steps = max(len(uat_sit_rows) - 1, 1)
    w_pass_coords, w_fail_coords, w_idle_coords = [], [], []
    w_points = []
    for idx, r in enumerate(uat_sit_rows):
        wx = round(w_pad_x + (w_usable_w * idx / float(w_steps)), 1)
        wy_p = round(w_pad_top + w_usable_h * (1 - (r["passed"] / max_uat_sit_val)), 1)
        wy_f = round(w_pad_top + w_usable_h * (1 - (r["failed"] / max_uat_sit_val)), 1)
        wy_i = round(w_pad_top + w_usable_h * (1 - (r["idle"] / max_uat_sit_val)), 1)
        w_pass_coords.append(f"{wx},{wy_p}")
        w_fail_coords.append(f"{wx},{wy_f}")
        w_idle_coords.append(f"{wx},{wy_i}")
        w_points.append(
            {
                "x": wx,
                "y_pass": wy_p,
                "y_fail": wy_f,
                "y_idle": wy_i,
                "short_label": r["short_label"],
                "label": r["label"],
                "passed": r["passed"],
                "failed": r["failed"],
                "idle": r["idle"],
                "total": r["total"],
                "pass_pct": r["pass_pct"],
            }
        )
    w_first_x = w_points[0]["x"]
    w_last_x = w_points[-1]["x"]
    uat_sit_wave = {
        "points": w_points,
        "pass_polyline": " ".join(w_pass_coords),
        "fail_polyline": " ".join(w_fail_coords),
        "idle_polyline": " ".join(w_idle_coords),
        "pass_area": " ".join([f"{w_first_x},{w_base_y}"] + w_pass_coords + [f"{w_last_x},{w_base_y}"]),
        "fail_area": " ".join([f"{w_first_x},{w_base_y}"] + w_fail_coords + [f"{w_last_x},{w_base_y}"]),
        "base_y": w_base_y,
    }

    # 3. Application Table Breakdown (banking_module) Passed / Failed / Idle
    app_rows_raw = list(
        cases_qs.values("banking_module")
        .annotate(
            total=Count("pk"),
            passed=Count("pk", filter=Q(test_result="pass")),
            failed=Count("pk", filter=Q(test_result="fail")),
        )
        .order_by("-total")[:10]
    )
    app_max_val = max([r["total"] for r in app_rows_raw] + [1])
    app_table_breakdown = []
    for row in app_rows_raw:
        app_name = (row["banking_module"] or "").strip() or "Unassigned"
        tot = row["total"]
        p_cnt = row["passed"]
        f_cnt = row["failed"]
        i_cnt = max(tot - p_cnt - f_cnt, 0)
        p_pct = round((p_cnt / tot) * 100, 1) if tot else 0.0
        f_pct = round((f_cnt / tot) * 100, 1) if tot else 0.0
        i_pct = round((i_cnt / tot) * 100, 1) if tot else 0.0
        app_table_breakdown.append(
            {
                "label": app_name,
                "total": tot,
                "passed": p_cnt,
                "failed": f_cnt,
                "idle": i_cnt,
                "pass_pct": p_pct,
                "fail_pct": f_pct,
                "idle_pct": i_pct,
                "ring_fail_offset": f"-{p_pct}",
                "ring_idle_offset": f"-{round(p_pct + f_pct, 1)}",
                "rel_pct": round((tot / app_max_val) * 100, 1) if tot else 0.0,
            }
        )

    exec_raw = []
    for row in (
        executions_qs.values("status__name", "status__color")
        .annotate(count=Count("pk"))
        .order_by("-count")
    ):
        status_name = row["status__name"] or "Unknown"
        exec_raw.append(
            {
                "label": status_name,
                "count": row["count"],
                "color": EXEC_COLORS.get(status_name.upper()) or row["status__color"] or None,
            }
        )

    # 14-day creation trend
    today = timezone.now().date()
    start_day = today - timedelta(days=13)
    daily_rows = (
        cases_qs.filter(create_date__date__gte=start_day)
        .annotate(day=TruncDate("create_date"))
        .values("day")
        .annotate(count=Count("pk"))
    )
    daily_map = {row["day"]: row["count"] for row in daily_rows if row["day"]}
    trend_points = [
        {
            "label": (start_day + timedelta(days=i)).strftime("%m/%d"),
            "count": daily_map.get(start_day + timedelta(days=i), 0),
        }
        for i in range(14)
    ]

    dept_case_rows = {
        row["department"]: row
        for row in cases_qs.values("department").annotate(
            d_total=Count("pk"),
            d_pass=Count("pk", filter=Q(test_result="pass")),
            d_fail=Count("pk", filter=Q(test_result="fail")),
            d_deferred=Count("pk", filter=Q(test_result="deferred")),
            d_pending=Count("pk", filter=Q(test_result="pending") | Q(test_result="")),
            d_critical=Count("pk", filter=Q(risk_level="critical")),
            d_approved=Count("pk", filter=Q(approval_status="approved")),
            d_regulatory=Count("pk", filter=Q(is_regulatory=True)),
        )
    }
    dept_plan_counts = {
        row["department"]: row["cnt"]
        for row in TestPlan.objects.values("department").annotate(cnt=Count("pk"))
    }
    dept_health_matrix = []
    for dept_key, dept_label in TestCase.DEPARTMENT_CHOICES:
        drow = dept_case_rows.get(dept_key, {})
        d_total = drow.get("d_total", 0) or 0
        d_pass = drow.get("d_pass", 0) or 0
        d_fail = drow.get("d_fail", 0) or 0
        d_deferred = drow.get("d_deferred", 0) or 0
        d_pending = drow.get("d_pending", 0) or 0
        d_critical = drow.get("d_critical", 0) or 0
        d_approved = drow.get("d_approved", 0) or 0
        d_regulatory = drow.get("d_regulatory", 0) or 0
        d_plans = dept_plan_counts.get(dept_key, 0) or 0
        d_idle = max(d_total - d_pass - d_fail, 0)
        dept_health_matrix.append(
            {
                "key": dept_key,
                "label": str(dept_label),
                "prefix": TestCase.DEPARTMENT_CODE_PREFIX.get(dept_key, "CBE"),
                "plan_count": d_plans,
                "total": d_total,
                "pass_count": d_pass,
                "fail_count": d_fail,
                "deferred_count": d_deferred,
                "pending_count": d_pending,
                "idle_count": d_idle,
                "critical_count": d_critical,
                "approved_count": d_approved,
                "regulatory_count": d_regulatory,
                "pass_pct": round((d_pass / d_total) * 100, 1) if d_total else 0.0,
                "fail_pct": round((d_fail / d_total) * 100, 1) if d_total else 0.0,
                "idle_pct": round((d_idle / d_total) * 100, 1) if d_total else 0.0,
                "approved_pct": round((d_approved / d_total) * 100, 1) if d_total else 0.0,
            }
        )

    dept_max_metric = max(
        [max(d["pass_count"], d["fail_count"], d["idle_count"]) for d in dept_health_matrix] + [1]
    )
    for d in dept_health_matrix:
        d["pass_bar_h"] = round((d["pass_count"] / dept_max_metric) * 100, 1) if d["pass_count"] else 0.0
        d["fail_bar_h"] = round((d["fail_count"] / dept_max_metric) * 100, 1) if d["fail_count"] else 0.0
        d["idle_bar_h"] = round((d["idle_count"] / dept_max_metric) * 100, 1) if d["idle_count"] else 0.0

    # SVG Radar / Spider Polygon Chart across all 4 CBE Departments (cx=160, cy=145, R=95)
    radar_cx, radar_cy, radar_r = 160.0, 145.0, 92.0
    radar_max = max([d["total"] for d in dept_health_matrix] + [1])
    radar_axes = []
    radar_total_pts, radar_pass_pts, radar_fail_pts = [], [], []
    radar_grid_polys = []
    n_axes = max(len(dept_health_matrix), 1)
    for ring_frac in (0.25, 0.5, 0.75, 1.0):
        ring_coords = []
        for idx in range(n_axes):
            ang = -math.pi / 2 + (2 * math.pi * idx / n_axes)
            rx = round(radar_cx + radar_r * ring_frac * math.cos(ang), 1)
            ry = round(radar_cy + radar_r * ring_frac * math.sin(ang), 1)
            ring_coords.append(f"{rx},{ry}")
        radar_grid_polys.append(" ".join(ring_coords))

    for idx, d in enumerate(dept_health_matrix):
        ang = -math.pi / 2 + (2 * math.pi * idx / n_axes)
        ax_x = round(radar_cx + radar_r * math.cos(ang), 1)
        ax_y = round(radar_cy + radar_r * math.sin(ang), 1)
        lx = round(radar_cx + (radar_r + 24) * math.cos(ang), 1)
        ly = round(radar_cy + (radar_r + 18) * math.sin(ang), 1)
        anchor = "middle"
        if math.cos(ang) > 0.35:
            anchor = "start"
        elif math.cos(ang) < -0.35:
            anchor = "end"
        radar_axes.append(
            {
                "label": d["prefix"],
                "full_label": d["label"],
                "x2": ax_x,
                "y2": ax_y,
                "lx": lx,
                "ly": ly,
                "anchor": anchor,
                "total": d["total"],
                "pass_count": d["pass_count"],
                "fail_count": d["fail_count"],
            }
        )
        t_r = radar_r * (d["total"] / radar_max) if radar_max else 0.0
        p_r = radar_r * (d["pass_count"] / radar_max) if radar_max else 0.0
        f_r = radar_r * (d["fail_count"] / radar_max) if radar_max else 0.0
        radar_total_pts.append(f"{round(radar_cx + t_r * math.cos(ang), 1)},{round(radar_cy + t_r * math.sin(ang), 1)}")
        radar_pass_pts.append(f"{round(radar_cx + p_r * math.cos(ang), 1)},{round(radar_cy + p_r * math.sin(ang), 1)}")
        radar_fail_pts.append(f"{round(radar_cx + f_r * math.cos(ang), 1)},{round(radar_cy + f_r * math.sin(ang), 1)}")

    dept_radar = {
        "cx": radar_cx,
        "cy": radar_cy,
        "grid_polys": radar_grid_polys,
        "axes": radar_axes,
        "total_poly": " ".join(radar_total_pts),
        "pass_poly": " ".join(radar_pass_pts),
        "fail_poly": " ".join(radar_fail_pts),
    }

    # SVG Bubble Constellation for Top 6 Application Tables (560x210 viewBox)
    bubble_slots = [
        (115, 102),
        (240, 74),
        (372, 105),
        (482, 78),
        (182, 162),
        (428, 164),
    ]
    bubble_max_cnt = max([a["total"] for a in app_table_breakdown[:6]] + [1])
    app_bubbles = []
    for idx, app in enumerate(app_table_breakdown[:6]):
        bx, by = bubble_slots[idx]
        radius = round(24 + (app["total"] / bubble_max_cnt) * 26, 1)
        if app["failed"] > app["passed"]:
            stroke_c, fill_c = "#fb7185", "rgba(251, 113, 133, 0.24)"
        elif app["pass_pct"] >= 50:
            stroke_c, fill_c = "#4ade80", "rgba(74, 222, 128, 0.22)"
        else:
            stroke_c, fill_c = "#fde047", "rgba(253, 224, 71, 0.22)"
        app_bubbles.append(
            {
                "label": app["label"][:14],
                "full_label": app["label"],
                "x": bx,
                "y": by,
                "r": radius,
                "total": app["total"],
                "pass_pct": app["pass_pct"],
                "stroke": stroke_c,
                "fill": fill_c,
            }
        )

    # Centered Severity Pyramid / Funnel (reuses single-pass case_agg counts)
    sev_order = [
        ("critical", "S1 Critical", "#fb7185"),
        ("high", "S2 High", "#fde047"),
        ("medium", "S3 Medium", "#a855f7"),
        ("low", "S4 Low", "#38bdf8"),
    ]
    sev_counts = {
        "critical": case_agg["sev_critical"] or 0,
        "high": case_agg["sev_high"] or 0,
        "medium": case_agg["sev_medium"] or 0,
        "low": case_agg["sev_low"] or 0,
    }
    sev_max = max(list(sev_counts.values()) + [1])
    severity_funnel = []
    for k, lbl, col in sev_order:
        cnt = sev_counts[k]
        severity_funnel.append(
            {
                "label": lbl,
                "count": cnt,
                "pct": round((cnt / total_cases) * 100, 1) if total_cases else 0.0,
                "width_pct": max(round((cnt / sev_max) * 100, 1), 22.0) if cnt > 0 else 18.0,
                "color": col,
            }
        )

    # 100-Cell Executive Readiness Waffle Matrix (1 cell = 1%)
    if total_cases > 0:
        w_pass = int(round((result_pass / total_cases) * 100))
        w_fail = int(round((result_fail / total_cases) * 100))
        w_pass = min(w_pass, 100)
        w_fail = min(w_fail, 100 - w_pass)
        w_idle = max(100 - w_pass - w_fail, 0)
    else:
        w_pass, w_fail, w_idle = 0, 0, 100
    outcome_waffle = (
        ["is-pass"] * w_pass + ["is-fail"] * w_fail + ["is-idle"] * w_idle
    )[:100]

    dept_labels = dict(TestPlan.DEPARTMENT_CHOICES)
    top_plans = list(
        TestPlan.objects.select_related("product").filter(is_active=True).order_by("-pk")[:15]
    )
    top_plan_ids = [tp.pk for tp in top_plans]
    plan_case_stats = {}
    plan_phase_stats = {}
    plans_with_cases_global = set()
    if top_plan_ids:
        for row in (
            cases_qs.filter(plan__in=top_plan_ids)
            .values("plan")
            .annotate(
                tp_total=Count("pk"),
                tp_pass=Count("pk", filter=Q(test_result="pass")),
                tp_fail=Count("pk", filter=Q(test_result="fail")),
                tp_approved=Count("pk", filter=Q(approval_status="approved")),
            )
        ):
            plan_case_stats[row["plan"]] = row

        for row in (
            executions_qs.filter(run__plan_id__in=top_plan_ids)
            .values("run__plan_id", "run__execution_phase")
            .annotate(
                p_cnt=Count("pk", filter=Q(status__weight__gt=0)),
                f_cnt=Count("pk", filter=Q(status__weight__lt=0)),
                i_cnt=Count("pk", filter=Q(status__weight=0)),
            )
        ):
            pid = row["run__plan_id"]
            pname = (row["run__execution_phase"] or "").strip().upper()
            bucket = plan_phase_stats.setdefault(pid, {})
            cur = bucket.setdefault(pname, [0, 0, 0])
            cur[0] += row["p_cnt"] or 0
            cur[1] += row["f_cnt"] or 0
            cur[2] += row["i_cnt"] or 0
            if pname.startswith("SIT"):
                sit_b = bucket.setdefault("SIT_ALL", [0, 0, 0])
                sit_b[0] += row["p_cnt"] or 0
                sit_b[1] += row["f_cnt"] or 0
                sit_b[2] += row["i_cnt"] or 0

        plans_with_cases_global = set(
            TestPlan.objects.filter(pk__in=top_plan_ids, cases__isnull=False).values_list("pk", flat=True)
        )

    top_plans_readiness = []
    for tp in top_plans:
        cstats = plan_case_stats.get(tp.pk, {})
        tp_total = cstats.get("tp_total", 0) or 0
        pstats = plan_phase_stats.get(tp.pk, {})
        has_any_exec = bool(pstats)
        if total_cases and not tp_total and not has_any_exec:
            if tp.pk not in plans_with_cases_global:
                continue
        tp_pass = cstats.get("tp_pass", 0) or 0
        tp_fail = cstats.get("tp_fail", 0) or 0
        tp_approved = cstats.get("tp_approved", 0) or 0

        u1p, u1f, u1i = pstats.get("UAT 1", [0, 0, 0])
        u2p, u2f, u2i = pstats.get("UAT 2", [0, 0, 0])
        u3p, u3f, u3i = pstats.get("UAT 3", [0, 0, 0])
        sp, sf, si = pstats.get("SIT_ALL", [0, 0, 0])
        u1t = u1p + u1f + u1i
        u2t = u2p + u2f + u2i
        u3t = u3p + u3f + u3i
        st = sp + sf + si
        all_cycle_tot = u1t + u2t + u3t + st
        all_cycle_pass = u1p + u2p + u3p + sp
        all_cycle_fail = u1f + u2f + u3f + sf
        all_cycle_idle = u1i + u2i + u3i + si

        top_plans_readiness.append(
            {
                "pk": tp.pk,
                "plan_code": tp.plan_code or f"TP-{tp.pk}",
                "name": tp.name,
                "test_type_display": tp.get_test_type_display(),
                "department_label": str(dept_labels.get(tp.department, tp.department or "—")),
                "product_name": tp.product.name if tp.product else "—",
                "case_count": tp_total,
                "pass_count": tp_pass,
                "fail_count": tp_fail,
                "approved_count": tp_approved,
                "pass_pct": round((tp_pass / tp_total) * 100, 1) if tp_total else 0.0,
                "uat1_pass": u1p, "uat1_fail": u1f, "uat1_idle": u1i, "uat1_total": u1t,
                "uat2_pass": u2p, "uat2_fail": u2f, "uat2_idle": u2i, "uat2_total": u2t,
                "uat3_pass": u3p, "uat3_fail": u3f, "uat3_idle": u3i, "uat3_total": u3t,
                "sit_pass": sp, "sit_fail": sf, "sit_idle": si, "sit_total": st,
                "cycle_total": all_cycle_tot,
                "cycle_pass": all_cycle_pass,
                "cycle_fail": all_cycle_fail,
                "cycle_idle": all_cycle_idle,
                "cycle_pass_pct": round((all_cycle_pass / all_cycle_tot) * 100, 1) if all_cycle_tot else 0.0,
                "cycle_fail_pct": round((all_cycle_fail / all_cycle_tot) * 100, 1) if all_cycle_tot else 0.0,
                "cycle_idle_pct": round((all_cycle_idle / all_cycle_tot) * 100, 1) if all_cycle_tot else 0.0,
                "ring_pass_offset": "0",
                "ring_fail_offset": f"-{round((all_cycle_pass / all_cycle_tot) * 100, 1) if all_cycle_tot else 0.0}",
                "ring_idle_offset": f"-{round(((all_cycle_pass + all_cycle_fail) / all_cycle_tot) * 100, 1) if all_cycle_tot else 0.0}",
            }
        )

    # Multi-series SVG line/area trajectory across UAT 1 -> UAT 2 -> UAT 3 -> SIT across Test Plans
    plan_cycle_totals = []
    for c_lbl, p_attr, f_attr, i_attr in (
        ("UAT 1", "uat1_pass", "uat1_fail", "uat1_idle"),
        ("UAT 2", "uat2_pass", "uat2_fail", "uat2_idle"),
        ("UAT 3", "uat3_pass", "uat3_fail", "uat3_idle"),
        ("SIT", "sit_pass", "sit_fail", "sit_idle"),
    ):
        plan_cycle_totals.append(
            {
                "label": c_lbl,
                "pass_val": sum(p[p_attr] for p in top_plans_readiness),
                "fail_val": sum(p[f_attr] for p in top_plans_readiness),
                "idle_val": sum(p[i_attr] for p in top_plans_readiness),
            }
        )

    line_w, line_h = 560, 175
    pad_x, pad_top, pad_bot = 52, 24, 30
    usable_w = line_w - pad_x * 2
    usable_h = line_h - pad_top - pad_bot
    base_y = pad_top + usable_h
    line_max = max(
        [max(pt["pass_val"], pt["fail_val"], pt["idle_val"]) for pt in plan_cycle_totals] + [1]
    )
    pass_coords, fail_coords, idle_coords = [], [], []
    plan_line_points = []
    for idx, pt in enumerate(plan_cycle_totals):
        px = round(pad_x + (usable_w * idx / 3.0), 1)
        py_p = round(pad_top + usable_h * (1 - (pt["pass_val"] / line_max)), 1)
        py_f = round(pad_top + usable_h * (1 - (pt["fail_val"] / line_max)), 1)
        py_i = round(pad_top + usable_h * (1 - (pt["idle_val"] / line_max)), 1)
        pass_coords.append(f"{px},{py_p}")
        fail_coords.append(f"{px},{py_f}")
        idle_coords.append(f"{px},{py_i}")
        plan_line_points.append(
            {
                "label": pt["label"],
                "x": px,
                "y_pass": py_p,
                "y_fail": py_f,
                "y_idle": py_i,
                "pass_val": pt["pass_val"],
                "fail_val": pt["fail_val"],
                "idle_val": pt["idle_val"],
            }
        )
    first_lx = plan_line_points[0]["x"]
    last_lx = plan_line_points[-1]["x"]
    plan_cycle_lines = {
        "points": plan_line_points,
        "pass_polyline": " ".join(pass_coords),
        "fail_polyline": " ".join(fail_coords),
        "idle_polyline": " ".join(idle_coords),
        "pass_area": " ".join([f"{first_lx},{base_y}"] + pass_coords + [f"{last_lx},{base_y}"]),
        "base_y": base_y,
    }

    return {
        "total_cases": total_cases,
        "approved_cases": approved_cases,
        "approved_pct": round((approved_cases / total_cases) * 100, 1) if total_cases else 0.0,
        "regulatory_cases": regulatory_cases,
        "regulatory_pct": round((regulatory_cases / total_cases) * 100, 1) if total_cases else 0.0,
        "automated_cases": automated_cases,
        "automated_pct": round((automated_cases / total_cases) * 100, 1) if total_cases else 0.0,
        "critical_high_cases": critical_high_cases,
        "test_result_pass_cases": result_pass,
        "test_result_fail_cases": result_fail,
        "test_result_deferred_cases": result_deferred,
        "test_result_pending_cases": result_pending,
        "test_result_pass_pct": test_result_pass_pct,
        "open_defects_count": open_defects_count,
        "total_defects_count": total_defects_count,
        "total_plans": TestPlan.objects.count(),
        "total_runs": TestRun.objects.count(),
        "total_execs": total_execs,
        "pass_rate": pass_rate,
        "product_bars": build_bar_items(
            _group_counts(cases_qs, "category__product__name")[:8]
        ),
        "department_bars": build_bar_items(
            _group_counts(cases_qs, "department", dict(TestCase.DEPARTMENT_CHOICES)),
            color_map=DEPARTMENT_COLORS,
        ),
        "module_bars": build_bar_items(
            _group_counts(cases_qs, "banking_module")[:10]
        ),
        "role_bars": build_bar_items(
            _group_counts(cases_qs, "role", fallback="Unassigned Role")[:8]
        ),
        "channel_bars": build_bar_items(
            _group_counts(cases_qs, "channel", dict(TestCase.CHANNEL_CHOICES))
        ),
        "risk_bars": build_bar_items(
            _group_counts(cases_qs, "risk_level", dict(TestCase.RISK_LEVEL_CHOICES)),
            color_map=RISK_COLORS,
        ),
        "priority_bars": build_bar_items(
            _group_counts(cases_qs, "priority__value")
        ),
        "case_status_bars": build_bar_items(
            _group_counts(cases_qs, "case_status__name")
        ),
        "test_result_donut": build_donut_chart(
            [
                {"label": "Pass", "count": result_pass, "color": RESULT_COLORS["Pass"]},
                {"label": "Fail", "count": result_fail, "color": RESULT_COLORS["Fail"]},
                {"label": "Deferred", "count": result_deferred, "color": RESULT_COLORS["Deferred"]},
                {"label": "Pending", "count": result_pending, "color": RESULT_COLORS["Pending"]},
            ]
        ),
        "department_donut": build_donut_chart(
            _group_counts(cases_qs, "department", dict(TestCase.DEPARTMENT_CHOICES)),
            color_map=DEPARTMENT_COLORS,
        ),
        "severity_donut": build_donut_chart(
            _group_counts(cases_qs, "risk_level", dict(TestCase.RISK_LEVEL_CHOICES)),
            color_map=RISK_COLORS,
        ),
        "approval_donut": build_donut_chart(
            _group_counts(
                cases_qs, "approval_status", dict(TestCase.APPROVAL_STATUS_CHOICES)
            ),
            color_map=APPROVAL_COLORS,
        ),
        "exec_donut": build_donut_chart(exec_raw),
        "compliance_donut": build_donut_chart(
            [
                {"label": "Regulatory / NBE", "count": regulatory_cases, "color": "#531459"},
                {
                    "label": "Standard Banking",
                    "count": max(total_cases - regulatory_cases, 0),
                    "color": "#c59b27",
                },
            ]
        ),
        "automation_donut": build_donut_chart(
            [
                {"label": "Automated", "count": automated_cases, "color": "#3b0b40"},
                {
                    "label": "Manual",
                    "count": max(total_cases - automated_cases, 0),
                    "color": "#eab308",
                },
            ]
        ),
        "trend_chart": build_trend_chart(trend_points),
        "uat_sit_breakdown": uat_sit_rows,
        "uat_sit_wave": uat_sit_wave,
        "plan_cycle_lines": plan_cycle_lines,
        "app_table_breakdown": app_table_breakdown,
        "dept_radar": dept_radar,
        "app_bubbles": app_bubbles,
        "severity_funnel": severity_funnel,
        "outcome_waffle": outcome_waffle,
        "dept_health_matrix": dept_health_matrix,
        "top_plans_readiness": top_plans_readiness,
    }

