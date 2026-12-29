from decimal import Decimal

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError

from apps.accounts.models import User
from apps.feedback.models import PriorityConfig, Theme


class LoginForm(forms.Form):
    username = forms.CharField(
        label="Identifiant",
        max_length=150,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Ex. admin, rh ou employe",
                "autocomplete": "username",
            }
        ),
    )
    password = forms.CharField(
        label="Mot de passe",
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Votre mot de passe",
                "autocomplete": "current-password",
            }
        ),
    )


class UserRoleForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["role", "department", "is_active"]


class ThemeForm(forms.ModelForm):
    class Meta:
        model = Theme
        fields = ["name", "description", "color", "is_active"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 2}),
            "color": forms.TextInput(attrs={"type": "color"}),
        }


class PriorityConfigForm(forms.ModelForm):
    class Meta:
        model = PriorityConfig
        fields = ["vote_weight", "age_weight", "theme_weight", "similarity_threshold"]
        widgets = {
            "vote_weight": forms.NumberInput(attrs={"step": "0.01", "min": "0", "max": "1"}),
            "age_weight": forms.NumberInput(attrs={"step": "0.01", "min": "0", "max": "1"}),
            "theme_weight": forms.NumberInput(attrs={"step": "0.01", "min": "0", "max": "1"}),
            "similarity_threshold": forms.NumberInput(attrs={"step": "0.01", "min": "0.10", "max": "0.99"}),
        }

    def clean(self):
        cleaned = super().clean()
        v = cleaned.get("vote_weight")
        a = cleaned.get("age_weight")
        t = cleaned.get("theme_weight")
        if v is not None and a is not None and t is not None:
            total = Decimal(str(v)) + Decimal(str(a)) + Decimal(str(t))
            if abs(total - Decimal("1.00")) > Decimal("0.001"):
                raise ValidationError(
                    f"La somme des pondérations doit être exactement égale à 1,00 (actuellement {total:.2f})."
                )
        return cleaned


class AccountCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            "username",
            "role",
            "first_name",
            "last_name",
            "email",
            "department",
            "employee_code",
        )
        labels = {"username": "Identifiant", "employee_code": "Matricule (automatique si vide)"}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        allowed = []
        if actor.is_hr_or_admin:
            allowed.append(User.Role.EMPLOYEE)
        if actor.is_admin:
            allowed.append(User.Role.HR_MANAGER)
        self.fields["role"].choices = [(r.value, r.label) for r in allowed]
        self.fields["username"].help_text = ""
        self.fields["department"].required = False

    def clean_department(self):
        return self.cleaned_data["department"] or "Général"

    def clean_employee_code(self):
        code = self.cleaned_data["employee_code"]
        if code and User.objects.filter(employee_code__iexact=code).exists():
            raise ValidationError("Ce matricule existe déjà.")
        return code or None

    def clean_email(self):
        email = self.cleaned_data["email"]
        if email and User.objects.filter(email__iexact=email).exists():
            raise ValidationError("Cette adresse est déjà utilisée.")
        return email
