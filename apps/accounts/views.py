from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.forms import LoginForm, PriorityConfigForm, ThemeForm, UserRoleForm
from apps.accounts.models import User
from apps.accounts.permissions import admin_required
from apps.feedback.models import PriorityConfig, Theme
from apps.feedback.tasks import recalculate_priorities_task


def login_view(request):
    if request.user.is_authenticated:
        return redirect("analytics:dashboard")

    form = LoginForm(request.POST or None)
    error_message = None

    if request.method == "POST" and form.is_valid():
        user = authenticate(
            request,
            username=form.cleaned_data["username"].strip(),
            password=form.cleaned_data["password"],
        )
        if user is not None:
            login(request, user)
            next_url = request.GET.get("next") or request.POST.get("next")
            if next_url and next_url.startswith("/"):
                return redirect(next_url)
            if user.is_hr_or_admin:
                return redirect("analytics:dashboard")
            return redirect("feedback:list")
        error_message = "Identifiant ou mot de passe incorrect."

    return render(
        request,
        "accounts/login.html",
        {
            "form": form,
            "error_message": error_message,
            "next": request.GET.get("next", ""),
            "demo_mode": settings.DEMO_MODE,
        },
    )


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "Vous êtes maintenant déconnecté.")
    return redirect("accounts:login")


@admin_required
def administration_view(request):
    config = PriorityConfig.get_solo()
    config_form = PriorityConfigForm(instance=config)
    theme_form = ThemeForm()
    users = User.objects.all().order_by("role", "username")
    themes = Theme.objects.all().order_by("name")

    return render(
        request,
        "accounts/administration.html",
        {
            "config": config,
            "config_form": config_form,
            "theme_form": theme_form,
            "users": users,
            "themes": themes,
            "roles": User.Role.choices,
        },
    )


@admin_required
@require_POST
def update_user_role_view(request, user_id: int):
    target_user = get_object_or_404(User, pk=user_id)
    form = UserRoleForm(request.POST, instance=target_user)
    if form.is_valid():
        form.save()
        messages.success(
            request,
            f"Le rôle de {target_user.get_full_name() or target_user.username} a été mis à jour ({target_user.get_role_display()}).",
        )
    else:
        messages.error(request, "Impossible de mettre à jour cet utilisateur.")
    return redirect("accounts:administration")


@admin_required
@require_POST
def create_or_update_theme_view(request, theme_id: int | None = None):
    instance = get_object_or_404(Theme, pk=theme_id) if theme_id else None
    form = ThemeForm(request.POST, instance=instance)
    if form.is_valid():
        theme = form.save()
        action = "modifié" if instance else "créé"
        messages.success(request, f"Le thème « {theme.name} » a été {action}.")
    else:
        messages.error(request, f"Erreur sur le thème : {form.errors.as_text()}")
    return redirect("accounts:administration")


@admin_required
@require_POST
def toggle_theme_view(request, theme_id: int):
    theme = get_object_or_404(Theme, pk=theme_id)
    theme.is_active = not theme.is_active
    theme.save(update_fields=["is_active"])
    state = "activé" if theme.is_active else "désactivé"
    messages.success(request, f"Le thème « {theme.name} » a été {state}.")
    return redirect("accounts:administration")


@admin_required
@require_POST
def update_priority_config_view(request):
    config = PriorityConfig.get_solo()
    form = PriorityConfigForm(request.POST, instance=config)
    if form.is_valid():
        with transaction.atomic():
            updated = form.save(commit=False)
            updated.updated_by = request.user
            updated.save()
            transaction.on_commit(lambda: recalculate_priorities_task.delay())
        messages.success(
            request,
            "Pondérations et seuil de similarité mis à jour. Recalcul des priorités lancé.",
        )
    else:
        for err in form.non_field_errors():
            messages.error(request, err)
        for field, errs in form.errors.items():
            if field != "__all__":
                messages.error(request, f"{field} : {' '.join(errs)}")
    return redirect("accounts:administration")
