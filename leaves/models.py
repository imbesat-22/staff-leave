from django.core.exceptions import ValidationError
from django.db import models


class Department(models.Model):
    name = models.CharField(max_length=100, unique=True)
    min_staff_present = models.PositiveIntegerField(default=1)

    def __str__(self):
        return self.name


class Employee(models.Model):
    name = models.CharField(max_length=100)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="employees")
    annual_leave_quota = models.PositiveIntegerField(default=20)
    joining_date = models.DateField()

    def __str__(self):
        return f"{self.name} ({self.department})"

    @property
    def initials(self):
        """Ali Raza -> AR (shown in the round badge next to a name)."""
        return "".join(word[0] for word in self.name.split()[:2]).upper()


class LeaveRequest(models.Model):
    ANNUAL, SICK, UNPAID = "annual", "sick", "unpaid"
    LEAVE_TYPES = [(ANNUAL, "Annual"), (SICK, "Sick"), (UNPAID, "Unpaid")]

    PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
    STATUSES = [(PENDING, "Pending"), (APPROVED, "Approved"), (REJECTED, "Rejected")]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leaves")
    leave_type = models.CharField(max_length=10, choices=LEAVE_TYPES)
    start_date = models.DateField()
    end_date = models.DateField()
    working_days = models.PositiveIntegerField(default=0, editable=False)
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING)

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return f"{self.employee.name}: {self.start_date} to {self.end_date}"

    def clean(self):
        """Check all leave rules and fill in working_days."""
        from .services import check_leave  # imported here to avoid a circular import

        if not (self.employee_id and self.start_date and self.end_date):
            return  # a required field is missing; Django reports that itself
        if self.status == self.REJECTED:
            return

        # Notice is counted from the day of applying, so it is checked only
        # for a new request or when its dates or type are changed.
        unchanged = LeaveRequest.objects.filter(
            pk=self.pk, start_date=self.start_date,
            end_date=self.end_date, leave_type=self.leave_type,
        ).exists()
        working_days, errors = check_leave(self, check_notice=not unchanged)
        if errors:
            raise ValidationError(errors)
        self.working_days = working_days
