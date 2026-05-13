from django.urls import path
from . import views

urlpatterns = [
    path("auth/login", views.LoginView.as_view()),
    path("bank/upload", views.BankUploadProxyView.as_view()),
    path("bank/purge", views.BankPurgeView.as_view()),
    path("sync", views.SyncView.as_view()),
    path("data", views.DataView.as_view()),
    path("profiling", views.ProfilingView.as_view()),
    path("sync/audit", views.SyncAuditView.as_view()),
    path("sync/<uuid:job_id>/validation", views.ValidationEventsView.as_view()),
]
