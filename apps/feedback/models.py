from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify
from pgvector.django import HnswIndex, VectorField


class Theme(models.Model):
    name = models.CharField(max_length=120, unique=True, verbose_name="Nom du thème")
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    description = models.TextField(blank=True, default="", verbose_name="Description")
    color = models.CharField(max_length=20, default="#6366F1", verbose_name="Couleur")
    is_active = models.BooleanField(default=True, verbose_name="Actif")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Thème"
        verbose_name_plural = "Thèmes"
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class SuggestionGroup(models.Model):
    name = models.CharField(max_length=200, verbose_name="Nom du groupe")
    description = models.TextField(blank=True, default="", verbose_name="Description")
    keywords = models.JSONField(default=list, blank=True, verbose_name="Mots-clés TF-IDF")
    is_manual_override = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="Modifié manuellement (protégé)",
    )
    suggestion_count = models.PositiveIntegerField(default=0, verbose_name="Nombre de suggestions")
    total_votes = models.PositiveIntegerField(default=0, verbose_name="Total des votes")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Groupe intelligent"
        verbose_name_plural = "Groupes intelligents"
        ordering = ["-suggestion_count", "-total_votes", "name"]

    def recompute_stats(self) -> None:
        agg = self.suggestions.aggregate(
            cnt=models.Count("id"),
            votes=models.Sum("vote_count"),
        )
        self.suggestion_count = agg["cnt"] or 0
        self.total_votes = agg["votes"] or 0
        self.save(update_fields=["suggestion_count", "total_votes", "updated_at"])

    def __str__(self) -> str:
        return self.name


class Suggestion(models.Model):
    class Status(models.TextChoices):
        RECU = "RECU", "Reçu"
        ETUDIE = "ETUDIE", "Étudié"
        RETENU = "RETENU", "Retenu"
        REALISE = "REALISE", "Réalisé"

    class PriorityLevel(models.TextChoices):
        CRITIQUE = "CRITIQUE", "Critique"
        ELEVEE = "ELEVEE", "Élevée"
        MOYENNE = "MOYENNE", "Moyenne"
        FAIBLE = "FAIBLE", "Faible"

    original_title = models.CharField(max_length=240, verbose_name="Titre original")
    original_description = models.TextField(verbose_name="Description originale")
    preprocessed_text = models.TextField(blank=True, default="", verbose_name="Texte prétraité")
    keywords = models.JSONField(default=list, blank=True, verbose_name="Mots-clés extraits")

    theme = models.ForeignKey(
        Theme,
        on_delete=models.PROTECT,
        related_name="suggestions",
        verbose_name="Thème",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="suggestions",
        verbose_name="Auteur",
    )
    is_anonymous = models.BooleanField(default=False, verbose_name="Soumission anonyme")

    group = models.ForeignKey(
        SuggestionGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="suggestions",
        verbose_name="Groupe intelligent",
    )
    is_manual_override = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="Regroupement manuel protégé",
    )

    embedding = VectorField(dimensions=384, null=True, blank=True, verbose_name="Vecteur sémantique")

    # Denormalized indexed fields for fast SQL sorting/filtering
    vote_count = models.PositiveIntegerField(default=0, db_index=True, verbose_name="Nombre de votes")
    priority_score = models.FloatField(default=0.0, db_index=True, verbose_name="Score de priorité")
    priority_level = models.CharField(
        max_length=20,
        choices=PriorityLevel.choices,
        default=PriorityLevel.FAIBLE,
        db_index=True,
        verbose_name="Niveau de priorité",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RECU,
        db_index=True,
        verbose_name="Statut",
    )

    created_at = models.DateTimeField(default=timezone.now, db_index=True, verbose_name="Date de soumission")
    updated_at = models.DateTimeField(auto_now=True)

    # Cached milestone timestamps
    studied_at = models.DateTimeField(null=True, blank=True, verbose_name="Passée à Étudié le")
    accepted_at = models.DateTimeField(null=True, blank=True, verbose_name="Passée à Retenu le")
    implemented_at = models.DateTimeField(null=True, blank=True, verbose_name="Passée à Réalisé le")

    class Meta:
        verbose_name = "Suggestion"
        verbose_name_plural = "Suggestions"
        ordering = ["-priority_score", "-created_at"]
        indexes = [
            HnswIndex(
                name="suggestion_embedding_hnsw",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
            models.Index(fields=["status", "theme"], name="idx_suggestion_status_theme"),
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._orig_title_guard = self.original_title
        self._orig_desc_guard = self.original_description

    def save(self, *args, **kwargs):
        # Guarantee immutability of original_title and original_description after creation
        if self.pk is not None:
            update_fields = kwargs.get("update_fields")
            checking_title = update_fields is None or "original_title" in update_fields
            checking_desc = update_fields is None or "original_description" in update_fields
            if (checking_title and self.original_title != self._orig_title_guard) or (
                checking_desc and self.original_description != self._orig_desc_guard
            ):
                raise ValueError(
                    "Le titre et la description d'origine d'une suggestion sont immuables."
                )
        super().save(*args, **kwargs)
        self._orig_title_guard = self.original_title
        self._orig_desc_guard = self.original_description

    @property
    def reference_code(self) -> str:
        return f"FB-{self.pk:03d}" if self.pk else "FB-NEW"

    @property
    def is_completed(self) -> bool:
        return self.status == self.Status.REALISE

    def display_author_for(self, viewer) -> str:
        if self.is_anonymous:
            if viewer and (viewer.is_authenticated and (viewer.pk == self.author_id or viewer.is_hr_or_admin)):
                suffix = " (anonyme pour les employés)"
                name = self.author.get_full_name() or self.author.username
                return f"{name}{suffix}"
            return "Employé anonyme"
        return self.author.get_full_name() or self.author.username

    def __str__(self) -> str:
        return f"{self.reference_code} — {self.original_title[:60]}"


class Vote(models.Model):
    suggestion = models.ForeignKey(
        Suggestion,
        on_delete=models.CASCADE,
        related_name="votes",
        verbose_name="Suggestion",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feedback_votes",
        verbose_name="Employé",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Vote"
        verbose_name_plural = "Votes"
        constraints = [
            models.UniqueConstraint(
                fields=["suggestion", "user"],
                name="unique_vote_per_user_suggestion",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} → {self.suggestion.reference_code}"


class StatusHistory(models.Model):
    suggestion = models.ForeignKey(
        Suggestion,
        on_delete=models.CASCADE,
        related_name="status_history",
        verbose_name="Suggestion",
    )
    previous_status = models.CharField(
        max_length=20,
        choices=Suggestion.Status.choices,
        null=True,
        blank=True,
        verbose_name="Statut précédent",
    )
    new_status = models.CharField(
        max_length=20,
        choices=Suggestion.Status.choices,
        verbose_name="Nouveau statut",
    )
    changed_at = models.DateTimeField(default=timezone.now, db_index=True, verbose_name="Modifié le")
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="status_changes",
        verbose_name="Modifié par",
    )
    comment = models.TextField(blank=True, default="", verbose_name="Commentaire")

    class Meta:
        verbose_name = "Historique de statut"
        verbose_name_plural = "Historiques de statuts"
        ordering = ["changed_at", "pk"]

    def __str__(self) -> str:
        prev = self.previous_status or "Création"
        return f"{self.suggestion.reference_code}: {prev} → {self.new_status}"


class SentimentAnalysis(models.Model):
    class Label(models.TextChoices):
        POSITIF = "POSITIF", "Positif"
        NEUTRE = "NEUTRE", "Neutre"
        NEGATIF = "NEGATIF", "Négatif"

    suggestion = models.OneToOneField(
        Suggestion,
        on_delete=models.CASCADE,
        related_name="sentiment_analysis",
        verbose_name="Suggestion",
    )
    label = models.CharField(
        max_length=15,
        choices=Label.choices,
        db_index=True,
        verbose_name="Sentiment",
    )
    confidence = models.FloatField(
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
        verbose_name="Score de confiance",
    )
    raw_probabilities = models.JSONField(default=dict, blank=True, verbose_name="Probabilités brutes")
    model_name = models.CharField(max_length=160, verbose_name="Modèle IA")
    analyzed_at = models.DateTimeField(default=timezone.now, verbose_name="Analysé le")

    class Meta:
        verbose_name = "Analyse de sentiment"
        verbose_name_plural = "Analyses de sentiment"

    @property
    def confidence_pct(self) -> float:
        return round(self.confidence * 100.0, 1)

    def __str__(self) -> str:
        return f"{self.suggestion.reference_code}: {self.get_label_display()} ({self.confidence_pct}%)"


class PriorityConfig(models.Model):
    vote_weight = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal("0.50"),
        validators=[MinValueValidator(Decimal("0.00")), MaxValueValidator(Decimal("1.00"))],
        verbose_name="Poids des votes (w_v)",
    )
    age_weight = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal("0.20"),
        validators=[MinValueValidator(Decimal("0.00")), MaxValueValidator(Decimal("1.00"))],
        verbose_name="Poids de l'ancienneté (w_a)",
    )
    theme_weight = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal("0.30"),
        validators=[MinValueValidator(Decimal("0.00")), MaxValueValidator(Decimal("1.00"))],
        verbose_name="Poids de la fréquence du thème (w_t)",
    )
    similarity_threshold = models.FloatField(
        default=0.72,
        validators=[MinValueValidator(0.10), MaxValueValidator(0.99)],
        verbose_name="Seuil de similarité sémantique",
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="priority_config_updates",
    )

    class Meta:
        verbose_name = "Configuration des priorités & IA"
        verbose_name_plural = "Configuration des priorités & IA"

    def clean(self):
        super().clean()
        total = Decimal(str(self.vote_weight)) + Decimal(str(self.age_weight)) + Decimal(str(self.theme_weight))
        if abs(total - Decimal("1.00")) > Decimal("0.001"):
            raise ValidationError(
                f"La somme des pondérations doit être égale à 1,00 (actuellement {total:.2f})."
            )

    def save(self, *args, **kwargs):
        self.pk = 1
        self.full_clean()
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls) -> "PriorityConfig":
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                "vote_weight": Decimal("0.50"),
                "age_weight": Decimal("0.20"),
                "theme_weight": Decimal("0.30"),
                "similarity_threshold": 0.72,
            },
        )
        return obj

    def __str__(self) -> str:
        return f"Priorité (v={self.vote_weight}, a={self.age_weight}, t={self.theme_weight})"


class PriorityCalculation(models.Model):
    suggestion = models.OneToOneField(
        Suggestion,
        on_delete=models.CASCADE,
        related_name="priority_calculation",
        verbose_name="Suggestion",
    )
    raw_votes = models.PositiveIntegerField(default=0)
    raw_age_days = models.FloatField(default=0.0)
    raw_theme_frequency = models.PositiveIntegerField(default=0)

    norm_votes = models.FloatField(default=0.0)
    norm_age = models.FloatField(default=0.0)
    norm_theme = models.FloatField(default=0.0)

    vote_weight = models.FloatField(default=0.50)
    age_weight = models.FloatField(default=0.20)
    theme_weight = models.FloatField(default=0.30)

    weighted_votes = models.FloatField(default=0.0)
    weighted_age = models.FloatField(default=0.0)
    weighted_theme = models.FloatField(default=0.0)

    total_score = models.FloatField(default=0.0)
    priority_level = models.CharField(
        max_length=20,
        choices=Suggestion.PriorityLevel.choices,
        default=Suggestion.PriorityLevel.FAIBLE,
    )
    is_completed_frozen = models.BooleanField(default=False)
    calculated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "Détail de calcul de priorité"
        verbose_name_plural = "Détails de calculs de priorité"

    def __str__(self) -> str:
        return f"{self.suggestion.reference_code}: {self.total_score:.2f} ({self.get_priority_level_display()})"


class GroupMergeHistory(models.Model):
    source_group_id = models.IntegerField(verbose_name="ID du groupe source")
    source_group_name = models.CharField(max_length=200, verbose_name="Nom du groupe source")
    target_group = models.ForeignKey(
        SuggestionGroup,
        on_delete=models.SET_NULL,
        null=True,
        related_name="merge_histories",
        verbose_name="Groupe cible",
    )
    target_group_name = models.CharField(max_length=200, verbose_name="Nom du groupe cible")
    moved_suggestion_ids = models.JSONField(default=list, verbose_name="IDs déplacés")
    merged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="group_merges",
        verbose_name="Fusionné par",
    )
    merged_at = models.DateTimeField(default=timezone.now, verbose_name="Fusionné le")

    class Meta:
        verbose_name = "Historique de fusion de groupes"
        verbose_name_plural = "Historiques de fusions de groupes"
        ordering = ["-merged_at"]

    def __str__(self) -> str:
        return f"{self.source_group_name} → {self.target_group_name} ({len(self.moved_suggestion_ids)} suggestions)"
