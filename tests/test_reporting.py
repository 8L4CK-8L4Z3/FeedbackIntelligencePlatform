"""Test 7 — Filtered exports (CSV utf-8-sig, Excel .xlsx, WeasyPrint PDF)."""

import csv
import io

import pytest
from django.urls import reverse
from openpyxl import load_workbook

from apps.feedback.models import SentimentAnalysis, Suggestion
from apps.reporting.models import Report


@pytest.mark.django_db
def test_filtered_exports_csv_excel_pdf(client, hr_user, employee_user, theme_teletravail, theme_outils):
    s1 = Suggestion.objects.create(
        original_title="Suggestion télétravail accentuée éèêœç",
        original_description="Améliorer l'organisation hybride pour toute l'équipe.",
        theme=theme_teletravail,
        author=employee_user,
        status=Suggestion.Status.RETENU,
        vote_count=7,
    )
    SentimentAnalysis.objects.create(
        suggestion=s1,
        label=SentimentAnalysis.Label.POSITIF,
        confidence=0.88,
        model_name="mock",
    )
    s2 = Suggestion.objects.create(
        original_title="Suggestion IT exclue",
        original_description="Ne doit pas apparaître avec le filtre thème.",
        theme=theme_outils,
        author=employee_user,
        status=Suggestion.Status.RECU,
        vote_count=2,
    )
    SentimentAnalysis.objects.create(
        suggestion=s2,
        label=SentimentAnalysis.Label.NEGATIF,
        confidence=0.75,
        model_name="mock",
    )

    client.force_login(hr_user)
    params = {"theme": theme_teletravail.pk, "status": "RETENU"}

    # 1. CSV (utf-8-sig)
    csv_resp = client.get(reverse("reporting:export_csv"), params)
    assert csv_resp.status_code == 200
    assert csv_resp.content.startswith(b"\xef\xbb\xbf")
    text = csv_resp.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert len(rows) == 2  # header + 1 filtered row
    assert "accentuée éèêœç" in rows[1][2]

    # 2. Excel (.xlsx)
    xlsx_resp = client.get(reverse("reporting:export_excel"), params)
    assert xlsx_resp.status_code == 200
    assert len(xlsx_resp.content) > 1000
    wb = load_workbook(io.BytesIO(xlsx_resp.content))
    assert "Synthèse KPI" in wb.sheetnames
    assert "Suggestions filtrées" in wb.sheetnames
    ws = wb["Suggestions filtrées"]
    assert ws.max_row == 2  # header + 1 filtered row
    assert ws.cell(row=2, column=1).value == s1.reference_code

    # 3. PDF (WeasyPrint + matplotlib server-side charts)
    pdf_resp = client.get(reverse("reporting:export_pdf"), params)
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")
    assert len(pdf_resp.content) > 5000

    # Report records persisted
    assert Report.objects.filter(created_by=hr_user).count() == 3
    assert set(Report.objects.values_list("export_format", flat=True)) == {"CSV", "XLSX", "PDF"}
    assert all(r.row_count == 1 for r in Report.objects.all())
