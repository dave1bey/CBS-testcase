# -*- coding: utf-8 -*-
from django.conf import settings
from django.utils import timezone


def request_contents_processor(request):
    """
    Exposes only values that we need, not everything!
    """
    data = request.GET or request.POST
    return {
        "REQUEST__ALLOW_SELECT": data.get("allow_select"),
        "REQUEST__NEXT": data.get("next", ""),
        "REQUEST__NONAV": data.get("nonav"),
    }


def settings_processor(_request):
    """
    Django settings RequestContext Handler
    """
    return {"SETTINGS": settings}


def server_time_processor(_request):
    return {"SERVER_TIME": timezone.now()}


def pending_testing_notifications_processor(request):
    """Expose unfinished assigned TestExecutions and unrun TestCases for the topbar bell."""
    cached = getattr(request, "_cbe_pending_tests", None)
    if cached is not None:
        return {"CBE_PENDING_TESTS": cached}

    empty_payload = {"count": 0, "exec_count": 0, "case_count": 0, "items": []}
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {"CBE_PENDING_TESTS": empty_payload}

    path = getattr(request, "path", "") or ""
    if path.startswith(("/accounts/", "/admin/", "/json-rpc/", "/xml-rpc/")):
        return {"CBE_PENDING_TESTS": empty_payload}

    try:
        from django.db.models import Q
        from django.urls import reverse
        from tcms.inventory.models import get_request_tab_state
        from tcms.testcases.models import TestCase
        from tcms.testruns.models import TestExecution

        tab_state = get_request_tab_state(user, request=request)
        if (
            tab_state["is_director"]
            or tab_state.get("is_unassigned_locked")
            or not tab_state["caps"].get("can_execute_tests")
        ):
            request._cbe_pending_tests = empty_payload
            return {"CBE_PENDING_TESTS": empty_payload}

        pending_exec_rows = list(
            TestExecution.objects.filter(
                Q(assignee=user)
                | (Q(assignee__isnull=True) & Q(case__default_tester=user))
                | (
                    Q(assignee__isnull=True)
                    & Q(case__default_tester__isnull=True)
                    & Q(run__default_tester=user)
                ),
                status__weight=0,
                run__stop_date__isnull=True,
            )
            .values(
                "run_id",
                "run__run_code",
                "run__execution_phase",
                "case_id",
                "case__case_code",
                "case__summary",
                "status__name",
            )
            .order_by("-run_id", "sortkey", "pk")
            .distinct()
        )
        exec_count = len(pending_exec_rows)
        exec_case_ids = {row["case_id"] for row in pending_exec_rows if row["case_id"]}

        pending_case_rows = list(
            TestCase.objects.filter(
                default_tester=user,
                test_result="pending",
                executions__isnull=True,
            )
            .exclude(pk__in=exec_case_ids)
            .values("pk", "case_code", "test_type", "summary")
            .order_by("-pk")
            .distinct()
        )
        case_count = len(pending_case_rows)

        test_type_choices = getattr(TestCase._meta.get_field("test_type"), "choices", None) or ()
        test_type_labels = dict(test_type_choices)
        items = []
        execute_base = reverse("inventory-execute")
        for row in pending_exec_rows[:8]:
            run_code = row["run__run_code"] or f"TR-{row['run_id']}"
            case_code = row["case__case_code"] or f"TC-{row['case_id']}"
            items.append(
                {
                    "kind": "execution",
                    "code": f"{run_code} • {case_code}",
                    "phase": row["run__execution_phase"] or "UAT 1",
                    "summary": row["case__summary"],
                    "status": row["status__name"],
                    "url": f"{execute_base}?run_id={row['run_id']}",
                }
            )

        remaining_slots = max(0, 10 - len(items))
        for row in pending_case_rows[:remaining_slots]:
            case_code = row["case_code"] or f"TC-{row['pk']}"
            t_type = row["test_type"] or "functional"
            items.append(
                {
                    "kind": "case",
                    "code": case_code,
                    "phase": str(test_type_labels.get(t_type, t_type.title())),
                    "summary": row["summary"],
                    "status": "NOT RUN",
                    "url": reverse("testcases-get", args=[row["pk"]]),
                }
            )

        payload = {
            "count": exec_count + case_count,
            "exec_count": exec_count,
            "case_count": case_count,
            "items": items,
        }
        request._cbe_pending_tests = payload
        return {"CBE_PENDING_TESTS": payload}
    except Exception:
        return {"CBE_PENDING_TESTS": empty_payload}


def tab_access_processor(request):
    """Expose allowed portal tab keys, strict CBE role flags, and department scope."""
    from tcms.inventory.models import get_request_tab_state

    user = getattr(request, "user", None)
    if not user or not getattr(user, "is_authenticated", False):
        return {
            "CBE_ALLOWED_TABS": set(),
            "CBE_HAS_TAB_RESTRICTION": False,
            "CBE_FIRST_ALLOWED_URL": "/",
            "CBE_CAN_MANAGE_TABS": False,
            "CBE_ROLE_KEY": "",
            "CBE_ROLE_LABEL": "Guest",
            "CBE_ROLE_BADGE": "unassigned",
            "CBE_ROLE_CAPS": {},
            "CBE_DEPT_SCOPE": "",
            "CBE_DEPT_LABEL": "All Departments",
            "CBE_IS_UNASSIGNED": False,
        }

    try:
        state = get_request_tab_state(user, request=request)
        return {
            "CBE_ALLOWED_TABS": state["allowed_tabs"],
            "CBE_HAS_TAB_RESTRICTION": state["is_restricted"],
            "CBE_FIRST_ALLOWED_URL": state["first_url"] or "/",
            "CBE_CAN_MANAGE_TABS": state["can_manage"],
            "CBE_ROLE_KEY": state["role_key"],
            "CBE_ROLE_LABEL": state["role_label"],
            "CBE_ROLE_BADGE": state["role_badge"],
            "CBE_ROLE_CAPS": state["caps"],
            "CBE_DEPT_SCOPE": state["assigned_department"],
            "CBE_DEPT_LABEL": state["assigned_department_label"],
            "CBE_IS_UNASSIGNED": state["is_unassigned_locked"],
        }
    except Exception:
        return {
            "CBE_ALLOWED_TABS": set(),
            "CBE_HAS_TAB_RESTRICTION": True,
            "CBE_FIRST_ALLOWED_URL": "/",
            "CBE_CAN_MANAGE_TABS": bool(getattr(user, "is_superuser", False)),
            "CBE_ROLE_KEY": "unassigned",
            "CBE_ROLE_LABEL": "Unassigned",
            "CBE_ROLE_BADGE": "unassigned",
            "CBE_ROLE_CAPS": {},
            "CBE_DEPT_SCOPE": "",
            "CBE_DEPT_LABEL": "All Departments",
            "CBE_IS_UNASSIGNED": True,
        }
