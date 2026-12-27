from django.shortcuts import render

from apps.accounts.permissions import hr_or_admin_required
from apps.analytics.services import get_processing_time_metrics
from apps.feedback.models import SentimentAnalysis, Suggestion, Theme
from apps.reporting.exporters import export_csv, export_excel, export_pdf
from apps.reporting.filters import filter_suggestions
from apps.reporting.models import Report


@hr_or_admin_required
def reporting_index_view(request):
    qs, normalized = filter_suggestions(request.GET)
    processing = get_processing_time_metrics(queryset=qs)
    recent_reports = Report.objects.select_related("created_by")[:15]

    context = {
        "total_matching": qs.count(),
        "preview_items": qs[:15],
        "processing": processing,
        "filters": normalized,
        "selected_theme_ids": set(normalized["theme"]),
        "themes": Theme.objects.all().order_by("name"),
        "statuses": Suggestion.Status.choices,
        "sentiments": SentimentAnalysis.Label.choices,
        "recent_reports": recent_reports,
        "query_string": request.GET.urlencode(),
    }
    if request.htmx:
        return render(request, "reporting/partials/report_preview.html", context)
    return render(request, "reporting/index.html", context)


@hr_or_admin_required
def export_csv_view(request):
    qs, normalized = filter_suggestions(request.GET)
    count = qs.count()
    response = export_csv(qs)
    Report.objects.create(
        created_by=request.user,
        title="Export CSV des suggestions",
        filters_json=normalized,
        export_format=Report.ExportFormat.CSV,
        row_count=count,
    )
    return response


@hr_or_admin_required
def export_excel_view(request):
    qs, normalized = filter_suggestions(request.GET)
    count = qs.count()
    response = export_excel(qs, normalized)
    Report.objects.create(
        created_by=request.user,
        title="Export Excel analytique",
        filters_json=normalized,
        export_format=Report.ExportFormat.XLSX,
        row_count=count,
    )
    return response


@hr_or_admin_required
def export_pdf_view(request):
    qs, normalized = filter_suggestions(request.GET)
    count = qs.count()
    response = export_pdf(qs, normalized)
    Report.objects.create(
        created_by=request.user,
        title="Rapport exécutif PDF",
        filters_json=normalized,
        export_format=Report.ExportFormat.PDF,
        row_count=count,
    )
    return response
