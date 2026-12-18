from django.contrib import admin

from .models import Department, Employee, LeaveRequest


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ["name", "min_staff_present"]


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ["name", "department", "annual_leave_quota", "joining_date"]
    list_filter = ["department"]


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ["employee", "leave_type", "start_date", "end_date", "working_days", "status"]
    list_filter = ["status", "leave_type"]
    readonly_fields = ["working_days"]
