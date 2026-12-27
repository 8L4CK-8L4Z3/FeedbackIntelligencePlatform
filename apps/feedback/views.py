import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ai_engine.clustering_service import (
    find_similar_suggestions,
    merge_groups,
    move_suggestion_to_group,
)
from apps.accounts.permissions import hr_or_admin_required
from apps.feedback.forms import SuggestionCreateForm
from apps.feedback.models import (
    GroupMergeHistory,
    PriorityConfig,
    SentimentAnalysis,
    Suggestion,
    SuggestionGroup,
    Theme,
    Vote,
)
from apps.feedback.search import apply_french_search
from apps.feedback.services import (
    DuplicateVoteError,
    cast_vote,
    create_suggestion,
    transition_suggestion_status,
)
from apps.feedback.tasks import recluster_suggestions_task

SORT_MAPPING = {
    "priority_desc": ("-priority_score", "-created_at"),
    "priority_asc": ("priority_score", "created_at"),
    "votes_desc": ("-vote_count", "-priority_score"),
    "votes_asc": ("vote_count", "-priority_score"),
    "date_desc": ("-created_at",),
    "date_asc": ("created_at",),
    "title_asc": ("original_title",),
}


def _hx_toast(response: HttpResponse, message: str, level: str = "info") -> HttpResponse:
    response["HX-Trigger"] = json.dumps({"show-toast": {"message": message, "level": level}})
    return response


@login_required
def suggestion_list_view(request):
    qs = Suggestion.objects.select_related("theme", "author", "sentiment_analysis", "group")

    q = (request.GET.get("q") or "").strip()
    theme_id = request.GET.get("theme") or ""
    status = request.GET.get("status") or ""
    sentiment = request.GET.get("sentiment") or ""
    priority_level = request.GET.get("priority") or ""
    date_from = request.GET.get("date_from") or ""
    date_to = request.GET.get("date_to") or ""
    zero_votes = request.GET.get("zero_votes") == "1"
    sort = request.GET.get("sort") or ""

    has_relevance = False
    if q:
        qs, has_relevance = apply_french_search(qs, q)

    if theme_id.isdigit():
        qs = qs.filter(theme_id=int(theme_id))
    if status in dict(Suggestion.Status.choices):
        qs = qs.filter(status=status)
    if sentiment in dict(SentimentAnalysis.Label.choices):
        qs = qs.filter(sentiment_analysis__label=sentiment)
    if priority_level in dict(Suggestion.PriorityLevel.choices):
        qs = qs.filter(priority_level=priority_level)
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)
    if zero_votes:
        qs = qs.filter(vote_count=0)

    if sort in SORT_MAPPING:
        qs = qs.order_by(*SORT_MAPPING[sort])
    elif has_relevance:
        qs = qs.order_by("-relevance", "-priority_score")
    else:
        qs = qs.order_by("-priority_score", "-created_at")

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page", 1))

    voted_ids = set(
        Vote.objects.filter(
            user=request.user,
            suggestion_id__in=[s.pk for s in page_obj.object_list],
        ).values_list("suggestion_id", flat=True)
    )

    # Preserve query params without page for pagination links
    query_params = request.GET.copy()
    query_params.pop("page", None)

    context = {
        "page_obj": page_obj,
        "voted_ids": voted_ids,
        "themes": Theme.objects.filter(is_active=True),
        "statuses": Suggestion.Status.choices,
        "sentiments": SentimentAnalysis.Label.choices,
        "priority_levels": Suggestion.PriorityLevel.choices,
        "total_filtered": paginator.count,
        "query_string": query_params.urlencode(),
        "filters": {
            "q": q,
            "theme": theme_id,
            "status": status,
            "sentiment": sentiment,
            "priority": priority_level,
            "date_from": date_from,
            "date_to": date_to,
            "zero_votes": zero_votes,
            "sort": sort,
        },
    }

    if request.htmx:
        return render(request, "feedback/partials/suggestions_table.html", context)
    return render(request, "feedback/suggestion_list.html", context)


@login_required
def suggestion_create_view(request):
    form = SuggestionCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        suggestion = create_suggestion(
            title=form.cleaned_data["original_title"],
            description=form.cleaned_data["original_description"],
            theme=form.cleaned_data["theme"],
            author=request.user,
            is_anonymous=form.cleaned_data["is_anonymous"],
        )
        messages.success(
            request,
            f"Votre suggestion {suggestion.reference_code} a été enregistrée. L'analyse IA est en cours.",
        )
        return redirect("feedback:detail", pk=suggestion.pk)

    return render(request, "feedback/suggestion_form.html", {"form": form})


@login_required
def suggestion_detail_view(request, pk: int):
    suggestion = get_object_or_404(
        Suggestion.objects.select_related(
            "theme",
            "author",
            "group",
            "sentiment_analysis",
            "priority_calculation",
        ),
        pk=pk,
    )
    has_voted = Vote.objects.filter(suggestion=suggestion, user=request.user).exists()
    history = suggestion.status_history.select_related("changed_by").order_by("changed_at", "pk")
    similar_items = find_similar_suggestions(suggestion, limit=5)
    all_groups = SuggestionGroup.objects.all().order_by("name")

    return render(
        request,
        "feedback/suggestion_detail.html",
        {
            "suggestion": suggestion,
            "display_author": suggestion.display_author_for(request.user),
            "has_voted": has_voted,
            "history": history,
            "similar_items": similar_items,
            "statuses": Suggestion.Status.choices,
            "all_groups": all_groups,
        },
    )


@login_required
@require_POST
def vote_suggestion_view(request, pk: int):
    suggestion = get_object_or_404(Suggestion, pk=pk)
    try:
        updated = cast_vote(suggestion_id=suggestion.pk, user=request.user)
        if request.htmx:
            resp = render(
                request,
                "feedback/partials/vote_button.html",
                {"suggestion": updated, "has_voted": True, "size": request.POST.get("size", "sm")},
            )
            return _hx_toast(
                resp,
                f"Votre vote pour {updated.reference_code} a bien été pris en compte.",
                level="success",
            )
        messages.success(request, f"Vote enregistré pour {updated.reference_code}.")
    except DuplicateVoteError as exc:
        if request.htmx:
            resp = render(
                request,
                "feedback/partials/vote_button.html",
                {"suggestion": suggestion, "has_voted": True, "size": request.POST.get("size", "sm")},
                status=409,
            )
            return _hx_toast(resp, str(exc), level="error")
        return HttpResponse(str(exc), status=409)

    return redirect("feedback:detail", pk=suggestion.pk)


@hr_or_admin_required
@require_POST
def change_status_view(request, pk: int):
    new_status = request.POST.get("new_status", "")
    comment = request.POST.get("comment", "")
    try:
        suggestion = transition_suggestion_status(
            suggestion_id=pk,
            new_status=new_status,
            user=request.user,
            comment=comment,
        )
        messages.success(
            request,
            f"Statut de {suggestion.reference_code} mis à jour : {suggestion.get_status_display()}.",
        )
    except ValueError as exc:
        messages.error(request, str(exc))

    next_url = request.POST.get("next")
    if next_url and next_url.startswith("/"):
        return redirect(next_url)
    return redirect("feedback:detail", pk=pk)


@login_required
def priority_ranking_view(request):
    config = PriorityConfig.get_solo()
    level_filter = request.GET.get("level") or ""
    include_completed = request.GET.get("include_completed", "1") != "0"

    qs = Suggestion.objects.select_related("theme", "priority_calculation", "sentiment_analysis")
    if level_filter in dict(Suggestion.PriorityLevel.choices):
        qs = qs.filter(priority_level=level_filter)
    if not include_completed:
        qs = qs.exclude(status=Suggestion.Status.REALISE)

    qs = qs.order_by("-priority_score", "-vote_count", "created_at")

    level_counts = {
        row["priority_level"]: row["cnt"]
        for row in Suggestion.objects.values("priority_level").annotate(cnt=Count("id"))
    }

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page", 1))

    return render(
        request,
        "feedback/priorities.html",
        {
            "config": config,
            "page_obj": page_obj,
            "level_counts": {
                "CRITIQUE": level_counts.get("CRITIQUE", 0),
                "ELEVEE": level_counts.get("ELEVEE", 0),
                "MOYENNE": level_counts.get("MOYENNE", 0),
                "FAIBLE": level_counts.get("FAIBLE", 0),
            },
            "level_filter": level_filter,
            "include_completed": include_completed,
            "zero_vote_count": Suggestion.objects.filter(vote_count=0).count(),
            "priority_levels": Suggestion.PriorityLevel.choices,
        },
    )


@login_required
def sentiment_overview_view(request):
    label_filter = request.GET.get("label") or ""
    theme_filter = request.GET.get("theme") or ""

    qs = SentimentAnalysis.objects.select_related("suggestion", "suggestion__theme").order_by(
        "-confidence", "-analyzed_at"
    )
    if label_filter in dict(SentimentAnalysis.Label.choices):
        qs = qs.filter(label=label_filter)
    if theme_filter.isdigit():
        qs = qs.filter(suggestion__theme_id=int(theme_filter))

    agg = SentimentAnalysis.objects.aggregate(
        total=Count("id"),
        pos=Count("id", filter=Q(label=SentimentAnalysis.Label.POSITIF)),
        neu=Count("id", filter=Q(label=SentimentAnalysis.Label.NEUTRE)),
        neg=Count("id", filter=Q(label=SentimentAnalysis.Label.NEGATIF)),
        avg_conf=Avg("confidence"),
    )
    total = agg["total"] or 0
    stats = {
        "total": total,
        "pos": agg["pos"] or 0,
        "neu": agg["neu"] or 0,
        "neg": agg["neg"] or 0,
        "pos_pct": round((agg["pos"] or 0) * 100.0 / total, 1) if total else 0.0,
        "neu_pct": round((agg["neu"] or 0) * 100.0 / total, 1) if total else 0.0,
        "neg_pct": round((agg["neg"] or 0) * 100.0 / total, 1) if total else 0.0,
        "avg_conf_pct": round((agg["avg_conf"] or 0.0) * 100.0, 1),
    }

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page", 1))

    return render(
        request,
        "feedback/sentiments.html",
        {
            "stats": stats,
            "page_obj": page_obj,
            "themes": Theme.objects.filter(is_active=True),
            "label_filter": label_filter,
            "theme_filter": theme_filter,
            "labels": SentimentAnalysis.Label.choices,
        },
    )


@login_required
def groups_list_view(request):
    groups = (
        SuggestionGroup.objects.prefetch_related("suggestions__theme", "suggestions__sentiment_analysis")
        .order_by("-is_manual_override", "-suggestion_count", "-total_votes", "name")
    )
    ungrouped = Suggestion.objects.filter(group__isnull=True).select_related("theme")
    merge_history = GroupMergeHistory.objects.select_related("merged_by", "target_group")[:20]
    config = PriorityConfig.get_solo()

    return render(
        request,
        "feedback/groups.html",
        {
            "groups": groups,
            "ungrouped": ungrouped,
            "merge_history": merge_history,
            "config": config,
            "total_groups": groups.count(),
            "protected_count": groups.filter(is_manual_override=True).count(),
        },
    )


@hr_or_admin_required
@require_POST
def merge_groups_view(request):
    source_ids_raw = request.POST.getlist("source_group_ids")
    target_id_raw = request.POST.get("target_group_id")

    if not target_id_raw or not target_id_raw.isdigit():
        messages.error(request, "Veuillez sélectionner un groupe cible valide.")
        return redirect("feedback:groups")

    source_ids = [int(x) for x in source_ids_raw if x.isdigit()]
    try:
        target = merge_groups(source_ids, int(target_id_raw), merged_by=request.user)
        messages.success(
            request,
            f"Fusion effectuée avec succès dans « {target.name} ». Toutes les suggestions et votes ont été préservés.",
        )
    except (ValueError, SuggestionGroup.DoesNotExist) as exc:
        messages.error(request, str(exc))
    return redirect("feedback:groups")


@hr_or_admin_required
@require_POST
def move_suggestion_group_view(request, pk: int):
    target_raw = request.POST.get("target_group_id", "")
    new_group_name = request.POST.get("new_group_name", "")
    target_id = int(target_raw) if target_raw.isdigit() else None

    try:
        suggestion = move_suggestion_to_group(
            suggestion_id=pk,
            target_group_id=target_id,
            user=request.user,
            new_group_name=new_group_name,
        )
        messages.success(
            request,
            f"{suggestion.reference_code} a été déplacée vers « {suggestion.group.name} » et protégée contre le regroupement auto.",
        )
    except (ValueError, SuggestionGroup.DoesNotExist) as exc:
        messages.error(request, str(exc))

    next_url = request.POST.get("next")
    if next_url and next_url.startswith("/"):
        return redirect(next_url)
    return redirect("feedback:groups")


@hr_or_admin_required
@require_POST
def rename_group_view(request, group_id: int):
    group = get_object_or_404(SuggestionGroup, pk=group_id)
    new_name = (request.POST.get("name") or "").strip()
    if new_name:
        group.name = new_name[:200]
        group.is_manual_override = True
        group.save(update_fields=["name", "is_manual_override", "updated_at"])
        messages.success(request, f"Groupe renommé en « {group.name} » et verrouillé.")
    return redirect("feedback:groups")


@hr_or_admin_required
@require_POST
def run_recluster_view(request):
    with transaction.atomic():
        transaction.on_commit(lambda: recluster_suggestions_task.delay())
    messages.success(
        request,
        "Regroupement sémantique relancé. Les groupes et déplacements manuels restent protégés.",
    )
    return redirect("feedback:groups")
