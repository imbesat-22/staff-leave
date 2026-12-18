from django import forms

from .models import LeaveRequest


class LeaveRequestForm(forms.ModelForm):
    """is_valid() also runs LeaveRequest.clean(), which checks all the rules."""

    leave_type = forms.ChoiceField(choices=LeaveRequest.LEAVE_TYPES, widget=forms.RadioSelect)

    class Meta:
        model = LeaveRequest
        fields = ["employee", "leave_type", "start_date", "end_date"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }
