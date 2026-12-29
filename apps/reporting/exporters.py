"""Filtered CSV (utf-8-sig), Excel (.xlsx), and WeasyPrint PDF + matplotlib exporters."""

from __future__ import annotations

import base64
import csv
import io
from collections import Counter

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from apps.analytics.services import get_processing_time_metrics
from apps.feedback.models import Suggestion


def _sentiment_label(s: Suggestion) -> str:
    sa = getattr(s, "sentiment_analysis", None)
    return sa.get_label_display() if sa else "Non analysé"


def _sentiment_conf(s: Suggestion) -> str:
    sa = getattr(s, "sentiment_analysis", None)
    return f"{sa.confidence_pct:.1f}%" if sa else "—"


def _csv_text(value):
    """Prevent spreadsheet programs from interpreting user text as formulas."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export_csv(queryset) -> HttpResponse:
    """Export filtered suggestions as UTF-8 with BOM (``utf-8-sig``) CSV for Excel."""
    buffer = io.StringIO()
    buffer.write("\ufeff")  # UTF-8 BOM for clean French accents in Excel
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(
        [
            "ID",
            "Date de soumission",
            "Titre original",
            "Description originale",
            "Thème",
            "Statut",
            "Sentiment",
            "Confiance IA",
            "Votes",
            "Score de priorité",
            "Niveau de priorité",
            "Groupe intelligent",
            "Mots-clés",
            "Étudiée le",
            "Retenue le",
            "Réalisée le",
        ]
    )
    for s in queryset:
        writer.writerow(
            [
                _csv_text(value)
                for value in [
                    s.reference_code,
                    s.created_at.strftime("%d/%m/%Y"),
                    s.original_title,
                    s.original_description,
                    s.theme.name,
                    s.get_status_display(),
                    _sentiment_label(s),
                    _sentiment_conf(s),
                    s.vote_count,
                    f"{s.priority_score:.2f}",
                    s.get_priority_level_display(),
                    s.group.name if s.group else "",
                    ", ".join(s.keywords or []),
                    s.studied_at.strftime("%d/%m/%Y") if s.studied_at else "",
                    s.accepted_at.strftime("%d/%m/%Y") if s.accepted_at else "",
                    s.implemented_at.strftime("%d/%m/%Y") if s.implemented_at else "",
                ]
            ]
        )

    filename = f"rapport_suggestions_{timezone.now().strftime('%Y%m%d_%H%M')}.csv"
    response = HttpResponse(buffer.getvalue().encode("utf-8"), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def export_excel(queryset, filters: dict) -> HttpResponse:
    """Export filtered suggestions as styled Excel (.xlsx) with KPI summary + data sheets."""
    items = list(queryset)
    wb = Workbook()

    # Sheet 1: KPI Summary
    ws_kpi = wb.active
    ws_kpi.title = "Synthèse KPI"

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    accent_fill = PatternFill(start_color="EEF2FF", end_color="EEF2FF", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    title_font = Font(color="0F172A", bold=True, size=14)
    bold_font = Font(bold=True, size=10)

    ws_kpi["A1"] = "Feedback Intelligence Platform — Synthèse analytique RH"
    ws_kpi["A1"].font = title_font
    ws_kpi["A2"] = f"Généré le {timezone.now().strftime('%d/%m/%Y à %H:%M')}"
    ws_kpi["A3"] = f"Filtres actifs : {filters}"

    total = len(items)
    completed = sum(1 for s in items if s.status == Suggestion.Status.REALISE)
    total_votes = sum(s.vote_count for s in items)
    avg_score = round(sum(s.priority_score for s in items) / total, 2) if total else 0.0
    rate = round(completed * 100.0 / total, 1) if total else 0.0
    processing = get_processing_time_metrics(queryset=queryset)

    kpi_rows = [
        ("Indicateur", "Valeur"),
        ("Total suggestions filtrées", total),
        ("Suggestions réalisées", completed),
        ("Suggestions en cours", total - completed),
        ("Taux de réalisation (%)", f"{rate:.1f}%"),
        ("Total des votes", total_votes),
        ("Score de priorité moyen", avg_score),
        (
            "Délai moyen global de réalisation (jours)",
            processing["overall"]["avg_total_realise"]
            if processing["overall"]["avg_total_realise"] is not None
            else "N/A",
        ),
    ]
    start_row = 5
    for idx, (label, val) in enumerate(kpi_rows):
        r = start_row + idx
        c1 = ws_kpi.cell(row=r, column=1, value=label)
        c2 = ws_kpi.cell(row=r, column=2, value=val)
        if idx == 0:
            c1.fill = header_fill
            c2.fill = header_fill
            c1.font = header_font
            c2.font = header_font
        else:
            c1.font = bold_font
            if idx % 2 == 1:
                c1.fill = accent_fill
                c2.fill = accent_fill

    # Theme summary block
    t_row = start_row + len(kpi_rows) + 2
    ws_kpi.cell(row=t_row, column=1, value="Comparaison par thème").font = title_font
    t_headers = [
        "Thème",
        "Total",
        "Réalisées",
        "En cours",
        "Reçu → Étudié (j)",
        "Étudié → Retenu (j)",
        "Retenu → Réalisé (j)",
        "Global (j)",
    ]
    for col_idx, h in enumerate(t_headers, start=1):
        cell = ws_kpi.cell(row=t_row + 1, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for offset, row_data in enumerate(processing["per_theme"], start=2):
        vals = [
            row_data["theme_name"],
            row_data["total"],
            row_data["completed_count"],
            row_data["in_progress_count"],
            row_data["avg_recu_etudie"] if row_data["avg_recu_etudie"] is not None else "—",
            row_data["avg_etudie_retenu"] if row_data["avg_etudie_retenu"] is not None else "—",
            row_data["avg_retenu_realise"] if row_data["avg_retenu_realise"] is not None else "—",
            row_data["avg_total_realise"] if row_data["avg_total_realise"] is not None else "—",
        ]
        for col_idx, val in enumerate(vals, start=1):
            ws_kpi.cell(row=t_row + offset, column=col_idx, value=val)

    for col_idx in range(1, 9):
        ws_kpi.column_dimensions[get_column_letter(col_idx)].width = 24 if col_idx == 1 else 18

    # Sheet 2: Filtered Suggestions Data
    ws_data = wb.create_sheet(title="Suggestions filtrées")
    headers = [
        "ID",
        "Date",
        "Titre original",
        "Description originale",
        "Thème",
        "Statut",
        "Sentiment",
        "Confiance IA",
        "Votes",
        "Score priorité",
        "Niveau priorité",
        "Groupe",
        "Mots-clés",
    ]
    for col_idx, h in enumerate(headers, start=1):
        cell = ws_data.cell(row=1, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for r_idx, s in enumerate(items, start=2):
        ws_data.cell(row=r_idx, column=1, value=s.reference_code)
        ws_data.cell(row=r_idx, column=2, value=s.created_at.strftime("%d/%m/%Y"))
        ws_data.cell(row=r_idx, column=3, value=s.original_title)
        ws_data.cell(row=r_idx, column=4, value=s.original_description)
        ws_data.cell(row=r_idx, column=5, value=s.theme.name)
        ws_data.cell(row=r_idx, column=6, value=s.get_status_display())
        ws_data.cell(row=r_idx, column=7, value=_sentiment_label(s))
        ws_data.cell(row=r_idx, column=8, value=_sentiment_conf(s))
        ws_data.cell(row=r_idx, column=9, value=s.vote_count)
        ws_data.cell(row=r_idx, column=10, value=round(s.priority_score, 2))
        ws_data.cell(row=r_idx, column=11, value=s.get_priority_level_display())
        ws_data.cell(row=r_idx, column=12, value=s.group.name if s.group else "")
        ws_data.cell(row=r_idx, column=13, value=", ".join(s.keywords or []))

    widths = [10, 12, 34, 52, 24, 12, 12, 12, 8, 13, 14, 24, 26]
    for idx, w in enumerate(widths, start=1):
        ws_data.column_dimensions[get_column_letter(idx)].width = w

    output = io.BytesIO()
    # Preserve imported text literally, including strings that begin with "=".
    for sheet in wb.worksheets:
        for row in sheet:
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"
    wb.save(output)
    output.seek(0)

    filename = f"rapport_suggestions_{timezone.now().strftime('%Y%m%d_%H%M')}.xlsx"
    response = HttpResponse(
        output.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _fig_to_base64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=140, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("ascii")


def _build_pdf_charts(items: list[Suggestion], processing: dict) -> dict[str, str]:
    charts: dict[str, str] = {}

    # 1. Sentiment distribution (clean donut ring + non-overlapping legend)
    sent_counter = Counter(_sentiment_label(s) for s in items)
    labels = ["Positif", "Neutre", "Négatif"]
    vals = [sent_counter.get(lbl, 0) for lbl in labels]
    total_sent = sum(vals)
    colors = ["#059669", "#D97706", "#E11D48"]
    fig, ax = plt.subplots(figsize=(4.4, 2.7))
    if total_sent > 0:
        wedges, _ = ax.pie(
            vals,
            colors=colors,
            startangle=140,
            wedgeprops={"width": 0.42, "edgecolor": "white", "linewidth": 1.5},
        )
        ax.text(0, 0.04, f"{total_sent}", ha="center", va="center", fontsize=14, fontweight="bold", color="#0F172A")
        ax.text(0, -0.18, "analysées", ha="center", va="center", fontsize=7.5, color="#64748B")
        legend_labels = [
            f"{lbl} ({val} · {val * 100.0 / total_sent:.0f}%)"
            for lbl, val in zip(labels, vals, strict=True)
        ]
        ax.legend(
            wedges,
            legend_labels,
            loc="upper center",
            bbox_to_anchor=(0.5, 0.02),
            ncol=1,
            frameon=False,
            fontsize=8,
        )
    else:
        ax.text(0.5, 0.5, "Aucune donnée", ha="center", va="center")
    ax.set_title("Répartition des sentiments", fontsize=10, fontweight="bold", color="#0F172A")
    charts["sentiment"] = _fig_to_base64(fig)

    # 2. Status distribution
    status_counter = Counter(s.get_status_display() for s in items)
    st_labels = ["Reçu", "Étudié", "Retenu", "Réalisé"]
    st_vals = [status_counter.get(lbl, 0) for lbl in st_labels]
    st_colors = ["#64748B", "#D97706", "#0891B2", "#059669"]
    fig, ax = plt.subplots(figsize=(4.4, 2.7))
    bars = ax.bar(st_labels, st_vals, color=st_colors, width=0.55)
    max_st = max(st_vals, default=0)
    ax.set_ylim(0, max_st * 1.2 + 1)
    for bar, val in zip(bars, st_vals, strict=True):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + max(0.4, max_st * 0.03),
            str(val),
            ha="center",
            va="bottom",
            fontsize=8.5,
            fontweight="bold",
            color="#0F172A",
        )
    ax.set_title("Répartition par statut", fontsize=10, fontweight="bold", color="#0F172A")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(labelsize=8.5)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    charts["status"] = _fig_to_base64(fig)

    # 3. Processing delay by theme (horizontal bar)
    delay_rows = [r for r in processing["per_theme"] if r["avg_total_realise"] is not None]
    if delay_rows:
        delay_rows.sort(key=lambda r: r["avg_total_realise"])
        d_vals = [r["avg_total_realise"] for r in delay_rows]
        max_d = max(d_vals, default=1.0)
        fig, ax = plt.subplots(figsize=(8.2, max(2.2, 0.38 * len(delay_rows) + 0.8)))
        hbars = ax.barh(
            [r["theme_name"] for r in delay_rows],
            d_vals,
            color="#2563EB",
            height=0.58,
        )
        ax.set_xlim(0, max_d * 1.18)
        for bar, val in zip(hbars, d_vals, strict=True):
            ax.text(
                bar.get_width() + max_d * 0.015,
                bar.get_y() + bar.get_height() / 2,
                f"{val:.1f} j".replace(".", ","),
                va="center",
                ha="left",
                fontsize=7.8,
                color="#0F172A",
            )
        ax.set_xlabel("Délai moyen de réalisation (jours)", fontsize=8.5)
        ax.set_title("Délai moyen de traitement par thème (suggestions réalisées)", fontsize=10, fontweight="bold", color="#0F172A")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.tick_params(labelsize=8)
        ax.grid(axis="x", linestyle="--", alpha=0.35)
        charts["delays"] = _fig_to_base64(fig)

    return charts


def export_pdf(queryset, filters: dict) -> HttpResponse:
    """Export filtered suggestions as WeasyPrint PDF with server-side matplotlib charts."""
    from weasyprint import HTML

    items = list(queryset)
    total = len(items)
    completed = sum(1 for s in items if s.status == Suggestion.Status.REALISE)
    total_votes = sum(s.vote_count for s in items)
    rate = round(completed * 100.0 / total, 1) if total else 0.0
    processing = get_processing_time_metrics(queryset=queryset)
    charts = _build_pdf_charts(items, processing)

    html_string = render_to_string(
        "pdf/report.html",
        {
            "generated_at": timezone.now(),
            "filters": filters,
            "kpis": {
                "total": total,
                "completed": completed,
                "in_progress": total - completed,
                "total_votes": total_votes,
                "realization_rate": rate,
                "avg_delay": processing["overall"]["avg_total_realise"],
            },
            "processing": processing,
            "charts": charts,
            "top_priorities": items[:20],
            "items": items[:100],
        },
    )

    pdf_bytes = HTML(string=html_string).write_pdf()
    filename = f"rapport_suggestions_{timezone.now().strftime('%Y%m%d_%H%M')}.pdf"
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
