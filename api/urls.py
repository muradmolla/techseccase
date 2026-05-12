from django.urls import path, include

urlpatterns = [
    path("api/", include("api.apps.core.urls")),
]
