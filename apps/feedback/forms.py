from django import forms

from apps.feedback.models import Suggestion, Theme


class SuggestionCreateForm(forms.ModelForm):
    theme = forms.ModelChoiceField(
        queryset=Theme.objects.filter(is_active=True),
        label="Thème",
        empty_label="Sélectionnez un thème...",
    )

    class Meta:
        model = Suggestion
        fields = ["original_title", "theme", "original_description", "is_anonymous"]
        labels = {
            "original_title": "Titre de la suggestion",
            "original_description": "Description détaillée",
            "is_anonymous": "Soumettre de manière anonyme",
        }
        widgets = {
            "original_title": forms.TextInput(
                attrs={
                    "placeholder": "Ex. Harmoniser les jours de télétravail entre équipes",
                }
            ),
            "original_description": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": "Décrivez le constat, la proposition d'amélioration et le bénéfice collectif attendu...",
                }
            ),
        }
