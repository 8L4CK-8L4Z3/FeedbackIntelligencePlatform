"""Account provisioning and file imports for authorized operators."""

import secrets

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods

from apps.feedback.forms import SuggestionCreateForm
from apps.feedback.models import Suggestion, Theme
from apps.feedback.services import create_suggestion
from apps.feedback.tasks import analyze_import_task

from .forms import AccountCreationForm
from .import_files import HEADERS, key, read_file, template_response
from .models import User
from .permissions import hr_or_admin_required


@hr_or_admin_required
@sensitive_post_parameters("password1", "password2")
@require_http_methods(["GET", "POST"])
def create_account(request):
    form = AccountCreationForm(
        request.POST if request.method == "POST" else None, actor=request.user
    )
    if form.is_valid():
        try:
            with transaction.atomic():
                account = form.save()
        except IntegrityError:
            form.add_error(None, "Identifiant ou matricule déjà utilisé. Vérifiez puis réessayez.")
        else:
            messages.success(
                request,
                f"Compte créé : {account.username} · {account.get_role_display()} · {account.employee_code}",
            )
            return redirect("accounts:create_account")
    return render(request, "accounts/account_form.html", {"form": form})


@login_required
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def password_change(request):
    form = PasswordChangeForm(request.user, request.POST if request.method == "POST" else None)
    if form.is_valid():
        update_session_auth_hash(request, form.save())
        messages.success(request, "Mot de passe modifié.")
        return redirect("feedback:list")
    return render(request, "accounts/account_form.html", {"form": form, "changing": True})


@hr_or_admin_required
@require_GET
def download_template(request, kind, fmt):
    if kind not in HEADERS or fmt not in ("xlsx", "csv"):
        raise Http404
    if kind == "comptes":
        sample = [
            "salma.demo",
            "Salma",
            "Amrani",
            "salma.demo@example.org",
            "Support",
            "",
            "Employé",
        ]
    else:
        theme = Theme.objects.filter(is_active=True).order_by("name").first()
        sample = [
            "Simplifier les demandes",
            "Créer un formulaire commun.",
            theme.name if theme else "Outils numériques",
            "",
            "Non",
        ]
        if sample[2].lstrip().startswith(("=", "+", "-", "@")):
            sample[2] = "Thème actif"
    return template_response(kind, fmt, sample)


def check_form(form):
    if not form.is_valid():
        raise ValidationError(
            [
                f"{form.fields[k].label if k in form.fields else 'Compte'} : {e}"
                for k, errors in form.errors.items()
                for e in errors
            ]
        )


def prepare_account(row, actor, seen):
    role = key(row.get("role", ""))
    if not role and row.get("role"):
        raise ValidationError("Rôle non reconnu.")
    if role in ("hrmanager", "responsablerh", "rh"):
        if not actor.is_admin:
            raise ValidationError("Seul un administrateur peut créer un compte RH.")
        role = User.Role.HR_MANAGER
    elif role in ("", "employe", "employee"):
        role = User.Role.EMPLOYEE
    else:
        raise ValidationError("Rôle non autorisé.")
    password = secrets.token_urlsafe(18)
    form = AccountCreationForm(
        {
            "username": row.get("identifiant", ""),
            "first_name": row.get("prenom", ""),
            "last_name": row.get("nom", ""),
            "employee_code": row.get("matricule", ""),
            "department": row.get("departement", ""),
            "email": row.get("email", ""),
            "role": role,
            "password1": password,
            "password2": password,
        },
        actor=actor,
    )
    check_form(form)
    keys = {
        (field, form.cleaned_data[field].casefold())
        for field in ("username", "email", "employee_code")
        if form.cleaned_data[field]
    }
    if seen & keys:
        raise ValidationError("Identifiant, e-mail ou matricule répété dans le fichier.")
    seen.update(keys)
    return form, password


def prepare_suggestion(row, actor, seen):
    name = row.get("theme", "")
    theme = Theme.objects.filter(is_active=True, name__iexact=name).first()
    if not theme:
        raise ValidationError("Thème inconnu ou désactivé.")
    author = actor
    if row.get("auteur"):
        author = User.objects.filter(
            username=row["auteur"], is_active=True, role=User.Role.EMPLOYEE, is_superuser=False
        ).first()
        if not author:
            raise ValidationError("Auteur inconnu. Indiquez l’identifiant d’un employé actif.")
    flag = row.get("anonyme", "").casefold()
    if flag not in ("oui", "non", "1", "0", "true", "false", "vrai", "faux", ""):
        raise ValidationError("La colonne Anonyme attend Oui ou Non.")
    form = SuggestionCreateForm(
        {
            "theme": theme.pk,
            "original_title": row.get("titre", ""),
            "original_description": row.get("description", ""),
            "is_anonymous": flag in ("oui", "1", "true", "vrai"),
        }
    )
    check_form(form)
    item = form.cleaned_data
    identifier = (author.pk, theme.pk, item["original_title"], item["original_description"])
    if (
        identifier in seen
        or Suggestion.objects.filter(
            author=author,
            theme=theme,
            original_title=identifier[2],
            original_description=identifier[3],
        ).exists()
    ):
        raise ValidationError("Suggestion déjà présente pour cet auteur et ce thème.")
    seen.add(identifier)
    return dict(
        author=author,
        theme=theme,
        title=identifier[2],
        description=identifier[3],
        is_anonymous=item["is_anonymous"],
    )


@hr_or_admin_required
@never_cache
@require_http_methods(["GET", "POST"])
def import_file(request, kind):
    if kind not in HEADERS:
        raise Http404
    accounts = kind == "comptes"
    errors = []
    context = {
        "kind": kind,
        "accounts": accounts,
        "errors": errors,
        "headers": HEADERS[kind],
        "themes": Theme.objects.filter(is_active=True).order_by("name"),
    }
    if request.method == "POST":
        try:
            rows = read_file(request.FILES.get("file"), kind)
        except ValidationError as exc:
            errors.extend(exc.messages)
        else:
            seen = set()
            prepared = []
            prepare = prepare_account if accounts else prepare_suggestion
            for number, row in rows:
                try:
                    prepared.append(prepare(row, request.user, seen))
                except ValidationError as exc:
                    errors.append(f"Ligne {number} : " + " ".join(exc.messages))
            if not errors:
                try:
                    with transaction.atomic():
                        if accounts:
                            # Reserve explicit codes before generating the automatic ones.
                            prepared.sort(
                                key=lambda pair: not pair[0].cleaned_data["employee_code"]
                            )
                            created = [(form.save(), password) for form, password in prepared]
                        else:
                            ids = [
                                create_suggestion(**item, imported_by=request.user).pk
                                for item in prepared
                            ]
                            transaction.on_commit(
                                lambda: analyze_import_task.delay(ids), robust=True
                            )
                except IntegrityError:
                    errors.append(
                        "Conflit à l’enregistrement. Vérifiez les doublons puis réessayez."
                    )
                else:
                    if accounts:
                        context["created"] = created
                    else:
                        messages.success(
                            request, f"Suggestions importées : {len(prepared)}. Analyse demandée."
                        )
                        return redirect("feedback:list")
    return render(request, "accounts/import.html", context)
