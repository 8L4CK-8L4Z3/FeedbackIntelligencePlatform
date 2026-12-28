"""Test 8 — Strict Role-Based Access Control enforcement for Employee, HR Manager, Admin."""

import pytest
from django.urls import reverse

from apps.feedback.models import Suggestion, SuggestionGroup


@pytest.mark.django_db
def test_rbac_enforcement_matrix(client, employee_user, hr_user, admin_user, theme_teletravail):
    s = Suggestion.objects.create(
        original_title="Idée test RBAC",
        original_description="Vérification des permissions.",
        theme=theme_teletravail,
        author=employee_user,
    )
    g1 = SuggestionGroup.objects.create(name="G1")
    g2 = SuggestionGroup.objects.create(name="G2")

    # 1. Employee: blocked from status change, group merge, HR reports, Admin
    client.force_login(employee_user)
    assert client.post(reverse("feedback:change_status", args=[s.pk]), {"new_status": "ETUDIE"}).status_code == 403
    assert client.post(reverse("feedback:merge_groups"), {"source_group_ids": [g1.pk], "target_group_id": g2.pk}).status_code == 403
    assert client.get(reverse("reporting:index")).status_code == 403
    assert client.get(reverse("reporting:export_csv")).status_code == 403
    assert client.get(reverse("accounts:administration")).status_code == 403

    # Employee CAN view suggestions list
    assert client.get(reverse("feedback:list")).status_code == 200

    # 2. HR Manager: allowed reports & status changes, blocked from Admin-only settings
    client.force_login(hr_user)
    assert client.get(reverse("reporting:index")).status_code == 200
    assert client.post(reverse("feedback:change_status", args=[s.pk]), {"new_status": "ETUDIE"}).status_code == 302
    assert client.get(reverse("accounts:administration")).status_code == 403
    assert client.post(reverse("accounts:update_priority_config"), {}).status_code == 403

    # 3. Admin: allowed everywhere
    client.force_login(admin_user)
    assert client.get(reverse("analytics:dashboard")).status_code == 200
    assert client.get(reverse("feedback:list")).status_code == 200
    assert client.get(reverse("reporting:index")).status_code == 200
    assert client.get(reverse("accounts:administration")).status_code == 200


@pytest.mark.django_db
def test_anonymous_author_masked_in_timeline(client, admin_user, employee_user, theme_teletravail):
    from apps.feedback.models import StatusHistory

    admin_user.first_name = "Claire"
    admin_user.last_name = "SecretAuthor"
    admin_user.save()

    s = Suggestion.objects.create(
        original_title="Suggestion anonyme secrète",
        original_description="Ne doit jamais révéler son auteur aux employés.",
        theme=theme_teletravail,
        author=admin_user,
        is_anonymous=True,
    )
    StatusHistory.objects.create(
        suggestion=s,
        previous_status=None,
        new_status=Suggestion.Status.RECU,
        changed_by=admin_user,
        comment="Soumission initiale.",
    )

    # Another employee must NOT see author name in header OR workflow timeline
    client.force_login(employee_user)
    resp = client.get(reverse("feedback:detail", args=[s.pk]))
    body = resp.content.decode("utf-8")
    assert resp.status_code == 200
    assert "SecretAuthor" not in body
    assert "Employé anonyme" in body

    # Admin CAN see author identity
    client.force_login(admin_user)
    resp_admin = client.get(reverse("feedback:detail", args=[s.pk]))
    assert "SecretAuthor" in resp_admin.content.decode("utf-8")


@pytest.mark.django_db
def test_login_quick_fill_only_visible_in_demo_mode(client):
    from django.test import override_settings

    login_url = reverse("accounts:login")

    with override_settings(DEMO_MODE=False):
        resp_prod = client.get(login_url)
        body_prod = resp_prod.content.decode("utf-8")
        assert resp_prod.status_code == 200
        assert "Connexion à l'espace feedbacks" in body_prod
        assert "Pré-remplir en un clic" not in body_prod
        assert "Admin1234!" not in body_prod

    with override_settings(DEMO_MODE=True):
        resp_demo = client.get(login_url)
        body_demo = resp_demo.content.decode("utf-8")
        assert resp_demo.status_code == 200
        assert "Pré-remplir en un clic" in body_demo
        assert "Admin1234!" in body_demo
