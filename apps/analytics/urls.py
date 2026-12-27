from django.urls import path

from apps.analytics import views

app_name = "analytics"

urlpatterns = [
    path("", views.dashboard_view, name="dashboard"),
    path("analytics/api/charts/", views.charts_api_view, name="charts_api"),
    path("realisations/", views.realizations_view, name="realizations"),
]
