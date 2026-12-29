from io import BytesIO

import pytest
from django.contrib.auth import authenticate
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook

from apps.accounts.models import User
from apps.feedback.models import SentimentAnalysis, StatusHistory, Suggestion
from apps.reporting.exporters import export_csv, export_excel

pytestmark = pytest.mark.django_db


def upload(client, kind, content, ext="csv"):
    if isinstance(content, str):
        content = content.encode("utf-8-sig")
    return client.post(
        reverse("accounts:import_file", args=[kind]),
        {"file": SimpleUploadedFile(f"data.{ext}", content)},
    )


def book(*rows):
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    data = BytesIO()
    wb.save(data)
    return data.getvalue()


@pytest.mark.parametrize(
    "role,actor,ok",
    [
        ("EMPLOYEE", "hr_user", True),
        ("EMPLOYEE", "admin_user", True),
        ("HR_MANAGER", "admin_user", True),
        ("HR_MANAGER", "hr_user", False),
        ("ADMIN", "hr_user", False),
        ("ADMIN", "admin_user", False),
    ],
)
def test_account_permissions(client, request, role, actor, ok):
    user = request.getfixturevalue(actor)
    # Test an ordinary admin account, without Django superuser privileges.
    user.is_superuser = False
    user.save()
    client.force_login(user)
    url = reverse("accounts:create_account")
    assert client.get(url).status_code == 200
    password = "Xp-23!zzPass487"
    response = client.post(
        url,
        {
            "username": "newperson",
            "role": role,
            "password1": password,
            "password2": password,
            "is_superuser": "on",
            "is_staff": "on",
        },
    )
    if ok:
        assert response.status_code == 302
        created = authenticate(username="newperson", password=password)
        assert created.role == role and not created.is_superuser and not created.is_staff
        assert created.employee_code
    else:
        assert "role" in response.context["form"].errors
        assert not User.objects.filter(username="newperson").exists()


def test_employee_blocked(client, employee_user):
    client.force_login(employee_user)
    for name, args in [
        ("create_account", []),
        ("import_file", ["comptes"]),
        ("import_file", ["suggestions"]),
        ("import_template", ["comptes", "xlsx"]),
    ]:
        path = reverse("accounts:" + name, args=args)
        assert client.get(path).status_code == 403
        assert client.post(path).status_code == 403


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_templates(client, hr_user, theme_outils, fmt):
    client.force_login(hr_user)
    for kind in ["suggestions", "comptes"]:
        resp = client.get(reverse("accounts:import_template", args=[kind, fmt]))
        assert resp.status_code == 200
        assert upload(client, kind, resp.content, fmt).status_code in (200, 302)
    assert Suggestion.objects.count() == 1
    assert User.objects.get(username="salma.demo").role == User.Role.EMPLOYEE


def test_roles_and_initial_password(client, hr_user, admin_user):
    data = "Identifiant;Rôle;Prénom\nnew1;Employé;Nadia\nnew2;RH;Salma"
    client.force_login(hr_user)
    response = upload(client, "comptes", data)
    assert "Ligne 3" in response.content.decode()
    assert not User.objects.filter(username__startswith="new").exists()
    client.force_login(admin_user)
    response = upload(client, "comptes", data)
    assert "no-store" in response["Cache-Control"]
    assert User.objects.get(username="new2").role == User.Role.HR_MANAGER
    user, pwd = response.context["created"][0]
    assert user.check_password(pwd)
    client.force_login(user)
    new = "MY-VeryNewPwd!789"
    assert (
        client.post(
            reverse("accounts:password_change"),
            {"old_password": pwd, "new_password1": new, "new_password2": new},
        ).status_code
        == 302
    )
    assert authenticate(username=user.username, password=new)
    assert not authenticate(username=user.username, password=pwd)


def test_duplicate_and_bad_role(client, hr_user):
    client.force_login(hr_user)
    for data in [
        "Identifiant,Email\na,foo@example.com\nb,foo@example.com",
        "Identifiant\nA\na",
        "Identifiant,Rôle\nz,ADMIN",
        "Identifiant,role\nz,HR_MANAGER",
        "Identifiant,is_staff\nz,1",
        "Identifiant\ntest_rh",
    ]:
        assert upload(client, "comptes", data).context["errors"]
    assert User.objects.count() == 1


def test_excel_permissions_and_formula(client, hr_user):
    client.force_login(hr_user)
    for row in [["intrus", "RH"], ["=2+3", "Employé"]]:
        assert upload(client, "comptes", book(["Identifiant", "Rôle"], row), "xlsx").context[
            "errors"
        ]
    for data, ext in [(b"bad", "xlsx"), (b"", "csv"), (b"x", "xls"), (b"x" * 2100000, "csv")]:
        assert upload(client, "comptes", data, ext).context["errors"]
    assert User.objects.count() == 1


def test_import_suggestions(
    client, hr_user, theme_outils, employee_user, django_capture_on_commit_callbacks
):
    client.force_login(hr_user)
    data = 'Titre,Description,Thème,Auteur,Anonyme\nÉcrans,"Remplacer les écrans, svp",Outils numériques,test_emp,Oui'
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = upload(client, "suggestions", data)
    assert len(callbacks) == 1 and response.status_code == 302
    s = Suggestion.objects.get()
    assert s.is_anonymous and s.author == employee_user and s.original_title == "Écrans"
    assert StatusHistory.objects.get().new_status == "RECU"
    assert SentimentAnalysis.objects.filter(suggestion=s).exists()
    assert upload(client, "suggestions", data).context["errors"]
    assert Suggestion.objects.count() == 1


def test_invalid_row_rolls_back(
    client, admin_user, theme_outils, django_capture_on_commit_callbacks
):
    client.force_login(admin_user)
    with django_capture_on_commit_callbacks() as callbacks:
        resp = upload(
            client,
            "suggestions",
            "Titre;Description;Thème\nSujet;Un texte;Outils numériques\nErreur;Autre;Inconnu",
        )
    assert "Ligne 3" in resp.content.decode()
    assert not callbacks and not Suggestion.objects.exists()


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_import_exported_report(client, hr_user, theme_outils, employee_user, fmt):
    client.force_login(hr_user)
    Suggestion.objects.create(
        theme=theme_outils,
        author=employee_user,
        original_title="Titre A",
        original_description="Description originale",
        vote_count=3,
        status="RETENU",
    )
    items = Suggestion.objects.all()
    response = export_csv(items) if fmt == "csv" else export_excel(items, {})
    imported = upload(client, "suggestions", response.content, fmt)
    assert imported.status_code == 302
    new = Suggestion.objects.get(author=hr_user)
    assert new.vote_count == 0 and new.status == "RECU" and new.original_title == "Titre A"


def test_import_batch_audit(
    client, hr_user, theme_outils, employee_user, django_capture_on_commit_callbacks
):
    from openpyxl import load_workbook

    client.force_login(hr_user)
    data = "Titre;Description;Thème;Auteur\n=1+1;Exemple de texte;Outils numériques;test_emp\nAutre;Une idée;Outils numériques;test_emp"
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = upload(client, "suggestions", data)
    assert response.status_code == 302 and len(callbacks) == 1
    assert StatusHistory.objects.filter(changed_by=hr_user).count() == 2
    assert SentimentAnalysis.objects.count() == 2
    qs = Suggestion.objects.order_by("pk")
    wb = load_workbook(BytesIO(export_excel(qs, {}).content))
    assert wb["Suggestions filtrées"]["C2"].data_type == "s"
    assert "'=1+1" in export_csv(qs).content.decode()


def test_staff_rh_cannot_use_django_admin(client, hr_user):
    from django.contrib.auth.models import Permission

    hr_user.is_staff = True
    hr_user.save()
    hr_user.user_permissions.add(*Permission.objects.filter(content_type__app_label="accounts"))
    client.force_login(hr_user)
    assert client.get(reverse("admin:accounts_user_add")).status_code == 403
    assert (
        client.post(
            reverse("accounts:update_user_role", args=[hr_user.pk]), {"role": "ADMIN"}
        ).status_code
        == 403
    )
