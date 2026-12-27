from django.conf import settings
from django.db import models


class Report(models.Model):
    class ExportFormat(models.TextChoices):
        CSV = "CSV", "CSV (Excel UTF-8)"
        XLSX = "XLSX", "Excel (.xlsx)"
        PDF = "PDF", "PDF (Rapport exécutif)"

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="generated_reports",
        verbose_name="Généré par",
    )
    title = models.CharField(max_length=200, default="Rapport analytique des suggestions", verbose_name="Titre")
    filters_json = models.JSONField(default=dict, blank=True, verbose_name="Filtres appliqués")
    export_format = models.CharField(
        max_length=10,
        choices=ExportFormat.choices,
        verbose_name="Format",
    )
    row_count = models.PositiveIntegerField(default=0, verbose_name="Nombre de suggestions")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Créé le")

    class Meta:
        verbose_name = "Rapport"
        verbose_name_plural = "Rapports"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.export_format}) — {self.row_count} lignes"
