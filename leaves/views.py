from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import LeaveRequestForm
from .holidays import HolidayAPIError, HolidayCalendar
from .models import Department, Employee, LeaveRequest
from .services import (
    approved_leaves, build_planner, coverage_warnings, overlapping, remaining_quota,
)


def dashboard(request):
    today = timezone.localdate()
    departments = Department.objects.order_by("name")
    calendar = HolidayCalendar()
    today_holiday, upcoming, api_error = None, [], None
    try:
        today_holiday = calendar.holiday_name(today)
        upcoming = calendar.upcoming(today)
        warnings = coverage_warnings(departments, today, calendar)
        planner = build_planner(departments, today, calendar)
    except HolidayAPIError as exc:
        api_error = str(exc)
        warnings = coverage_warnings(departments, today)
        planner = build_planner(departments, today)

    quotas = []
    for employee in Employee.objects.select_related("department"):
        try:
            remaining = remaining_quota(employee, today.year, calendar)
        except HolidayAPIError:
            remaining = None  # a leave crossing New Year cannot be split without the API
        quotas.append({"employee": employee, "remaining": remaining})

    return render(request, "leaves/dashboard.html", {
        "today": today,
        "today_holiday": today_holiday,
        "upcoming": upcoming,
        "api_error": api_error,
        "on_leave": overlapping(approved_leaves(), today, today).select_related("employee__department"),
        "quotas": quotas,
        "warnings": warnings,
        "planner": planner,
    })


def leave_list(request):
    leaves = LeaveRequest.objects.select_related("employee__department")
    return render(request, "leaves/leave_list.html", {
        "pending": leaves.filter(status=LeaveRequest.PENDING).order_by("start_date"),
        "decided": leaves.exclude(status=LeaveRequest.PENDING),
    })


def apply_leave(request):
    form = LeaveRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        leave = form.save()
        messages.success(request, f"Request sent for {leave.employee.name}. Working days: {leave.working_days}.")
        return redirect("leave_list")
    return render(request, "leaves/leave_form.html", {"form": form})


@require_POST
def decide_leave(request, pk):
    """Approve or reject a pending request."""
    leave = get_object_or_404(LeaveRequest, pk=pk, status=LeaveRequest.PENDING)
    decision = request.POST.get("decision")
    if decision in (LeaveRequest.APPROVED, LeaveRequest.REJECTED):
        leave.status = decision
        try:
            leave.full_clean()  # check the rules again before approving
        except ValidationError as exc:
            messages.error(request, "Cannot approve: " + " ".join(exc.messages))
        else:
            leave.save()
            messages.success(request, f"Request {decision}.")
    return redirect("leave_list")
