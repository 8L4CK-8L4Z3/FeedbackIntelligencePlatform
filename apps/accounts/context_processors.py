from django.db.utils import OperationalError, ProgrammingError


def sidebar_context(request):
    """Inject live sidebar badge count and active navigation identifier."""
    count = 0
    if getattr(request, "user", None) and request.user.is_authenticated:
        try:
            from apps.feedback.models import Suggestion

            count = Suggestion.objects.count()
        except (OperationalError, ProgrammingError):
            count = 0

    path = getattr(request, "path", "/")
    active_nav = ""
    if path == "/":
        active_nav = "dashboard"
    elif path.startswith("/suggestions"):
        active_nav = "suggestions"
    elif path.startswith("/groupes"):
        active_nav = "groups"
    elif path.startswith("/sentiments"):
        active_nav = "sentiments"
    elif path.startswith("/priorites"):
        active_nav = "priorities"
    elif path.startswith("/realisations"):
        active_nav = "realizations"
    elif path.startswith("/rapports"):
        active_nav = "reports"
    elif path.startswith("/comptes/"):
        active_nav = "create_account"
    elif path.startswith("/importer/"):
        active_nav = "import"
    elif path.startswith("/administration"):
        active_nav = "admin"

    return {
        "sidebar_suggestion_count": count,
        "active_nav": active_nav,
    }
