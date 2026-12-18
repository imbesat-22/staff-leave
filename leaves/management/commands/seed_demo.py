"""python manage.py seed_demo  ->  adds sample data so the pages are not empty."""
from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from leaves.holidays import HolidayAPIError, HolidayCalendar
from leaves.models import Department, Employee, LeaveRequest


class Command(BaseCommand):
    help = "Add sample departments, employees and leaves"

    def handle(self, *args, **options):
        if Department.objects.exists():
            self.stdout.write("Data already exists, nothing added.")
            return

        staff = {}
        for dept_name, minimum, names in [
            ("IT", 2, ["Ali Raza", "Sara Khan", "Bilal Ahmed", "Hina Malik"]),
            ("HR", 1, ["Usman Tariq", "Ayesha Noor"]),
            ("Support", 1, ["Hamza Iqbal", "Zainab Shah"]),
        ]:
            department = Department.objects.create(name=dept_name, min_staff_present=minimum)
            for name in names:
                staff[name] = Employee.objects.create(
                    name=name, department=department, joining_date=date(2024, 1, 15)
                )

        # Two approved sick leaves that include today
        try:
            calendar = HolidayCalendar()
            start = timezone.localdate()
            while not calendar.is_working_day(start):
                start -= timedelta(days=1)
            end = timezone.localdate() + timedelta(days=1)
            while not calendar.is_working_day(end):
                end += timedelta(days=1)
        except HolidayAPIError as exc:
            self.stdout.write(f"{exc} Staff added, but no sample leaves.")
            return
        for name in ["Ali Raza", "Hamza Iqbal"]:
            leave = LeaveRequest(
                employee=staff[name], leave_type="sick", status="approved",
                start_date=start, end_date=end,
            )
            leave.full_clean()
            leave.save()

        # Raising the minimum afterwards makes the dashboard warning appear
        Department.objects.filter(name="Support").update(min_staff_present=2)
        self.stdout.write("Sample data added.")
