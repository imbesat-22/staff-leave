"""The leave rules: notice, long weekend, quota, overlap and coverage."""
from datetime import date, timedelta

from django.utils import timezone

from .holidays import HolidayAPIError, HolidayCalendar
from .models import Employee, LeaveRequest

MAX_LONG_WEEKEND_DAYS = 3


def overlapping(leaves, start, end):
    """Inclusive overlap rule: (startA <= endB) and (startB <= endA)."""
    return leaves.filter(start_date__lte=end, end_date__gte=start)


def approved_leaves():
    return LeaveRequest.objects.filter(status=LeaveRequest.APPROVED)


def days_in_year(calendar, start, end, year):
    """Working days of a leave that fall inside one calendar year."""
    first = max(start, date(year, 1, 1))
    last = min(end, date(year, 12, 31))
    return calendar.count_working_days(first, last)


def remaining_quota(employee, year, calendar, exclude_pk=None):
    """annual_leave_quota minus approved annual working days of that year."""
    leaves = approved_leaves().filter(employee=employee, leave_type=LeaveRequest.ANNUAL)
    leaves = overlapping(leaves, date(year, 1, 1), date(year, 12, 31))
    used = 0
    for leave in leaves.exclude(pk=exclude_pk):
        if leave.start_date.year == leave.end_date.year:
            used += leave.working_days
        else:  # crosses New Year: count only this year's part
            used += days_in_year(calendar, leave.start_date, leave.end_date, year)
    return employee.annual_leave_quota - used


def present_count(department, day, also_absent=None):
    """Employees of the department who are not on approved leave on `day`."""
    staff = Employee.objects.filter(department=department, joining_date__lte=day)
    absent_ids = set(
        overlapping(approved_leaves(), day, day).values_list("employee_id", flat=True)
    )
    if also_absent:
        absent_ids.add(also_absent.pk)
    return staff.exclude(pk__in=absent_ids).count()


def check_leave(leave, check_notice=True):
    """Check every rule. Returns (working_days, list of error messages)."""
    start, end, employee = leave.start_date, leave.end_date, leave.employee

    # Form rule 1: date order and joining date
    if start > end:
        return 0, ["Start date must be on or before the end date."]
    if start < employee.joining_date:
        return 0, [f"Leave cannot start before the joining date ({employee.joining_date})."]
    if end.year - start.year > 1:
        return 0, ["A leave cannot span more than two calendar years."]

    # Everything below needs the holiday API
    calendar = HolidayCalendar()
    try:
        return _check_with_calendar(leave, calendar, check_notice)
    except HolidayAPIError as exc:
        return 0, [f"{exc} Working days cannot be calculated, so the request is rejected."]


def _check_with_calendar(leave, calendar, check_notice):
    start, end, employee = leave.start_date, leave.end_date, leave.employee
    is_annual = leave.leave_type == LeaveRequest.ANNUAL
    errors = []

    working_days = calendar.count_working_days(start, end)

    # Cannot start or end on a weekend or public holiday
    for label, day in (("start", start), ("end", end)):
        if not calendar.is_working_day(day):
            reason = calendar.holiday_name(day) or day.strftime("%A")
            errors.append(f"Leave cannot {label} on {day} ({reason}).")
    if errors:
        return working_days, errors

    # Long-weekend rule
    if working_days > MAX_LONG_WEEKEND_DAYS and (
        calendar.touches_holiday(start, -1) or calendar.touches_holiday(end, +1)
    ):
        errors.append(
            f"Leave next to a public holiday can be at most {MAX_LONG_WEEKEND_DAYS} "
            f"working days (requested {working_days})."
        )

    # Notice rule (annual leave only)
    if is_annual and check_notice:
        needed = 14 if working_days > 5 else 2
        given = (start - timezone.localdate()).days
        if given < needed:
            errors.append(
                f"Annual leave of {working_days} working day(s) needs {needed} days' "
                f"notice (given: {max(given, 0)})."
            )

    # Form rule 2: remaining quota, checked for each year of the leave
    if is_annual:
        for year in range(start.year, end.year + 1):
            wanted = days_in_year(calendar, start, end, year)
            left = remaining_quota(employee, year, calendar, exclude_pk=leave.pk)
            if wanted > left:
                errors.append(
                    f"Not enough annual leave for {year}: {wanted} day(s) requested, {left} left."
                )

    # Form rule 3: no overlap with the employee's own approved leave
    own = approved_leaves().filter(employee=employee).exclude(pk=leave.pk)
    clash = overlapping(own, start, end).first()
    if clash:
        errors.append(
            f"Overlaps with approved leave from {clash.start_date} to {clash.end_date}."
        )

    # Form rule 4: department coverage on every day of the leave
    department = employee.department
    day = start
    while day <= end:
        present = present_count(department, day, also_absent=employee)
        if present < department.min_staff_present:
            errors.append(
                f"{department.name} would have only {present} staff present on {day} "
                f"(minimum {department.min_staff_present})."
            )
            break
        day += timedelta(days=1)

    return working_days, errors


def build_planner(departments, today, calendar=None, days=14):
    """Data for the planner table: one column per day, one row per employee.
    Without a calendar (API down) only weekends are marked as days off."""
    columns = []
    for offset in range(days):
        day = today + timedelta(days=offset)
        holiday = calendar.holiday_name(day) if calendar else None
        columns.append({"date": day, "holiday": holiday, "off": bool(holiday) or day.weekday() >= 5})

    leaves = list(
        overlapping(LeaveRequest.objects.all(), today, columns[-1]["date"])
        .exclude(status=LeaveRequest.REJECTED)
        .order_by("status")  # approved comes before pending
    )
    groups = []
    for department in departments:
        counts = []
        for column in columns:
            present = None if column["off"] else present_count(department, column["date"])
            low = present is not None and present < department.min_staff_present
            counts.append({"column": column, "present": present, "low": low})
        rows = []
        for employee in department.employees.order_by("name"):
            own = [leave for leave in leaves if leave.employee_id == employee.pk]
            cells = []
            for column in columns:
                day = column["date"]
                leave = next((l for l in own if l.start_date <= day <= l.end_date), None)
                cells.append({
                    "column": column,
                    "leave": leave,
                    "first": leave and leave.start_date == day,
                    "last": leave and leave.end_date == day,
                    "label": leave and day == max(leave.start_date, today),
                })
            rows.append({"employee": employee, "cells": cells})
        groups.append({"department": department, "counts": counts, "rows": rows})
    return {"columns": columns, "groups": groups}


def coverage_warnings(departments, today, calendar=None, days=7):
    """Days in the next `days` days (today included) with too few staff.
    Weekends and holidays are skipped because nobody is expected at work."""
    warnings = []
    for offset in range(days):
        day = today + timedelta(days=offset)
        if day.weekday() >= 5 or (calendar and not calendar.is_working_day(day)):
            continue
        for department in departments:
            present = present_count(department, day)
            if present < department.min_staff_present:
                warnings.append({"department": department, "day": day, "present": present})
    return warnings
