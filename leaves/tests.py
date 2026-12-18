"""python manage.py test  ->  checks every rule with a fake holiday list."""
from datetime import date
from unittest.mock import Mock, patch

import requests
from django.test import TestCase
from django.urls import reverse

from .holidays import HolidayCalendar
from .models import Department, Employee, LeaveRequest
from .services import remaining_quota

TODAY = date(2026, 4, 1)  # Wednesday

HOLIDAYS = {
    2026: [("2026-01-01", "New Year's Day"), ("2026-04-03", "Good Friday"),
           ("2026-05-04", "Early May Bank Holiday"), ("2026-12-25", "Christmas Day")],
    2027: [("2027-01-01", "New Year's Day"), ("2027-03-26", "Good Friday")],
}


def fake_get(url, timeout):
    year = int(url.split("/")[-2])
    data = [{"date": d, "name": n, "global": True, "counties": None} for d, n in HOLIDAYS[year]]
    data.append({"date": f"{year}-03-17", "name": "Saint Patrick's Day",
                 "global": False, "counties": ["GB-NIR"]})
    return Mock(json=lambda: data, raise_for_status=lambda: None)


class LeaveRulesTest(TestCase):
    def setUp(self):
        for target in (
            patch("leaves.holidays.requests.get", side_effect=fake_get),
            patch("django.utils.timezone.localdate", return_value=TODAY),
        ):
            mock = target.start()
            self.addCleanup(target.stop)
            if target.attribute == "get":
                self.api = mock
        self.it = Department.objects.create(name="IT", min_staff_present=1)
        self.ali = Employee.objects.create(name="Ali", department=self.it, joining_date=date(2025, 1, 1))
        self.sara = Employee.objects.create(name="Sara", department=self.it, joining_date=date(2025, 1, 1))

    def apply(self, start, end, kind="annual", employee=None):
        return self.client.post(reverse("apply_leave"), {
            "employee": (employee or self.ali).pk, "leave_type": kind,
            "start_date": start, "end_date": end,
        })

    def assertAccepted(self, *args, **kwargs):
        response = self.apply(*args, **kwargs)
        errors = response.context["form"].errors if response.context else ""
        self.assertEqual(response.status_code, 302, errors)
        return LeaveRequest.objects.latest("pk")

    def assertRejected(self, text, *args, **kwargs):
        before = LeaveRequest.objects.count()
        response = self.apply(*args, **kwargs)
        self.assertContains(response, text)
        self.assertEqual(LeaveRequest.objects.count(), before)

    def approved(self, start, end, days, employee=None, kind="annual"):
        return LeaveRequest.objects.create(
            employee=employee or self.ali, leave_type=kind, start_date=start,
            end_date=end, working_days=days, status="approved")

    # Working days
    def test_working_days_skip_weekend_and_holiday(self):
        leave = self.assertAccepted("2026-04-30", "2026-05-05", "sick")
        self.assertEqual(leave.working_days, 3)  # Thu, Fri, Tue
        self.assertEqual(leave.status, "pending")

    def test_regional_holiday_is_a_working_day(self):
        self.assertTrue(HolidayCalendar().is_working_day(date(2026, 3, 17)))
        with self.settings(HOLIDAY_REGION="GB-NIR"):
            self.assertFalse(HolidayCalendar().is_working_day(date(2026, 3, 17)))

    def test_two_years_call_api_for_both(self):
        leave = self.assertAccepted("2026-12-30", "2027-01-05", "sick")
        self.assertEqual(leave.working_days, 4)  # 30, 31 Dec and 4, 5 Jan
        years = {call.args[0].split("/")[-2] for call in self.api.call_args_list}
        self.assertEqual(years, {"2026", "2027"})

    def test_start_or_end_on_day_off(self):
        self.assertRejected("cannot start on 2026-04-18 (Saturday)", "2026-04-18", "2026-04-20")
        self.assertRejected("cannot end on 2026-05-04 (Early May Bank Holiday)", "2026-04-30", "2026-05-04")

    # Long weekend
    def test_long_weekend(self):
        self.assertAccepted("2026-05-05", "2026-05-07")
        self.assertRejected("at most 3", "2026-05-05", "2026-05-08")  # after the holiday
        self.assertRejected("at most 3", "2026-04-28", "2026-05-01")  # before it, across a weekend
        self.assertRejected("at most 3", "2026-12-28", "2026-12-31", "sick")  # holiday in next year

    # Notice
    def test_notice(self):
        self.assertRejected("needs 2 days", "2026-04-02", "2026-04-02")
        self.assertAccepted("2026-04-02", "2026-04-02", "sick")
        self.assertRejected("needs 14 days", "2026-04-14", "2026-04-21")
        self.assertAccepted("2026-04-15", "2026-04-22")  # exactly 14 days
        self.assertAccepted("2026-04-14", "2026-04-20")  # 5 days, short notice is fine

    def test_api_failure(self):
        self.api.side_effect = requests.ConnectionError
        self.assertRejected("Working days cannot be calculated", "2026-04-20", "2026-04-21")
        self.assertContains(self.client.get(reverse("dashboard")), "not available right now")

    # Form logic
    def test_date_order_and_joining_date(self):
        self.assertRejected("on or before the end date", "2026-04-21", "2026-04-20")
        self.assertRejected("joining date", "2024-12-30", "2024-12-31", "sick")

    def test_quota(self):
        self.approved(date(2026, 2, 2), date(2026, 2, 27), 18)
        self.assertAccepted("2026-04-20", "2026-04-21")
        self.assertRejected("3 day(s) requested, 2 left", "2026-04-20", "2026-04-22")
        self.assertAccepted("2026-04-20", "2026-04-22", "unpaid")

    def test_quota_is_split_between_years(self):
        self.approved(date(2026, 12, 30), date(2027, 1, 5), 4)
        calendar = HolidayCalendar()
        self.assertEqual(remaining_quota(self.ali, 2026, calendar), 18)
        self.assertEqual(remaining_quota(self.ali, 2027, calendar), 18)

    def test_overlap_is_inclusive(self):
        self.approved(date(2026, 4, 20), date(2026, 4, 22), 3)
        self.assertRejected("Overlaps", "2026-04-22", "2026-04-23")
        self.assertRejected("Overlaps", "2026-04-17", "2026-04-20")
        self.assertAccepted("2026-04-23", "2026-04-24")

    def test_department_coverage(self):
        self.approved(date(2026, 4, 22), date(2026, 4, 22), 1, employee=self.sara)
        self.assertRejected("IT would have only 0 staff present on 2026-04-22", "2026-04-20", "2026-04-23")
        self.assertAccepted("2026-04-20", "2026-04-21")

    # Approval
    def test_approval_checks_rules_again(self):
        first = self.assertAccepted("2026-04-20", "2026-04-20")
        second = self.assertAccepted("2026-04-20", "2026-04-20", employee=self.sara)
        for leave in (first, second):
            self.client.post(reverse("decide_leave", args=[leave.pk]), {"decision": "approved"})
            leave.refresh_from_db()
        self.assertEqual(first.status, "approved")
        self.assertEqual(second.status, "pending")  # IT would be empty

    def test_approval_does_not_repeat_notice_rule(self):
        leave = LeaveRequest.objects.create(
            employee=self.ali, leave_type="annual", start_date=TODAY, end_date=TODAY, working_days=1)
        self.client.post(reverse("decide_leave", args=[leave.pk]), {"decision": "approved"})
        leave.refresh_from_db()
        self.assertEqual(leave.status, "approved")

    # Dashboard
    def test_dashboard(self):
        self.approved(TODAY, date(2026, 4, 7), 4)
        Department.objects.update(min_staff_present=2)
        context = self.client.get(reverse("dashboard")).context
        self.assertIsNone(context["today_holiday"])
        self.assertEqual([h["days_left"] for h in context["upcoming"]], [2, 33, 268])
        self.assertEqual([l.employee for l in context["on_leave"]], [self.ali])
        self.assertEqual([r["remaining"] for r in context["quotas"]], [16, 20])
        # 3 Apr is a holiday, 4-5 Apr a weekend
        self.assertEqual([w["day"].day for w in context["warnings"]], [1, 2, 6, 7])
