from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("leaves/", views.leave_list, name="leave_list"),
    path("leaves/apply/", views.apply_leave, name="apply_leave"),
    path("leaves/<int:pk>/decide/", views.decide_leave, name="decide_leave"),
]
