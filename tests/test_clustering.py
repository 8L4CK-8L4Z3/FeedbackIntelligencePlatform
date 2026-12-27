"""Tests 2 & 3 — Group Merging preservation and Manual Clustering Protection."""

from datetime import timedelta

import pytest
from django.utils import timezone

from ai_engine.clustering_service import merge_groups, run_semantic_clustering
from ai_engine.embedding_service import embed_passage
from apps.feedback.models import GroupMergeHistory, Suggestion, SuggestionGroup


@pytest.mark.django_db
def test_group_merging_preserves_originals_and_records_history(hr_user, employee_user, theme_teletravail):
    date_a = timezone.now() - timedelta(days=30)
    date_b = timezone.now() - timedelta(days=15)

    group_a = SuggestionGroup.objects.create(name="Groupe A", keywords=["télétravail"])
    group_b = SuggestionGroup.objects.create(name="Groupe B", keywords=["horaires"])

    s1 = Suggestion.objects.create(
        original_title="Télétravail lundi",
        original_description="Description originale A1 intacte.",
        theme=theme_teletravail,
        author=employee_user,
        group=group_a,
        vote_count=5,
        created_at=date_a,
    )
    s2 = Suggestion.objects.create(
        original_title="Horaires souples",
        original_description="Description originale B1 intacte.",
        theme=theme_teletravail,
        author=employee_user,
        group=group_b,
        vote_count=3,
        created_at=date_b,
    )
    group_a.recompute_stats()
    group_b.recompute_stats()

    source_id = group_a.pk
    target = merge_groups([group_a.pk], group_b.pk, merged_by=hr_user)

    # Source deleted, target updated
    assert not SuggestionGroup.objects.filter(pk=source_id).exists()
    target.refresh_from_db()
    assert target.suggestion_count == 2
    assert target.total_votes == 8
    assert target.is_manual_override is True

    # All original fields preserved intact
    s1.refresh_from_db()
    s2.refresh_from_db()
    assert s1.group_id == target.pk
    assert s2.group_id == target.pk
    assert s1.original_title == "Télétravail lundi"
    assert s1.original_description == "Description originale A1 intacte."
    assert s1.created_at == date_a
    assert s1.vote_count == 5
    assert s1.is_manual_override is True

    # History recorded
    history = GroupMergeHistory.objects.get(source_group_id=source_id)
    assert history.source_group_name == "Groupe A"
    assert history.target_group_id == target.pk
    assert history.moved_suggestion_ids == [s1.pk]
    assert history.merged_by == hr_user


@pytest.mark.django_db
def test_manual_override_protected_during_reclustering(employee_user, theme_teletravail, theme_outils):
    manual_group = SuggestionGroup.objects.create(
        name="Groupe Curé RH",
        keywords=["manuel"],
        is_manual_override=True,
    )
    s_protected = Suggestion.objects.create(
        original_title="Télétravail hybride vendredi",
        original_description="Assouplir la charte de télétravail hybride.",
        theme=theme_teletravail,
        author=employee_user,
        group=manual_group,
        is_manual_override=True,
        embedding=embed_passage("Télétravail hybride vendredi"),
    )
    s_auto_1 = Suggestion.objects.create(
        original_title="Télétravail hybride jeudi",
        original_description="Harmoniser le télétravail hybride entre équipes.",
        theme=theme_teletravail,
        author=employee_user,
        is_manual_override=False,
        embedding=embed_passage("Télétravail hybride jeudi"),
    )
    s_auto_2 = Suggestion.objects.create(
        original_title="Remplacer les écrans scintillants",
        original_description="Mettre à niveau les écrans doubles des développeurs.",
        theme=theme_outils,
        author=employee_user,
        is_manual_override=False,
        embedding=embed_passage("Remplacer les écrans scintillants"),
    )

    stats = run_semantic_clustering(similarity_threshold=0.72)
    assert stats["protected_skipped"] == 1

    s_protected.refresh_from_db()
    s_auto_1.refresh_from_db()
    s_auto_2.refresh_from_db()

    # Protected suggestion retains exact manual group
    assert s_protected.group_id == manual_group.pk
    assert s_protected.is_manual_override is True
    assert SuggestionGroup.objects.filter(pk=manual_group.pk).exists()

    # Auto suggestions were clustered cleanly
    assert s_auto_1.group_id is not None
    assert s_auto_2.group_id is not None
