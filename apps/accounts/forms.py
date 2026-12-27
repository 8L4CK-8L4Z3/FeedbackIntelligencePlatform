from decimal import Decimal

from django import forms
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
