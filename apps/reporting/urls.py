from django.urls import path

from apps.reporting import views

app_name = "reporting"

urlpatterns = [
    path("rapports/", views.reporting_index_view, name="index"),
    path("rapports/export/csv/", views.export_csv_view, name="export_csv"),
    path("rapports/export/excel/", views.export_excel_view, name="export_excel"),
    path("rapports/export/pdf/", views.export_pdf_view, name="export_pdf"),
]
