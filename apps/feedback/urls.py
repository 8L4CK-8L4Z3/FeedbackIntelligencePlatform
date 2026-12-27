from django.urls import path

from apps.feedback import views

app_name = "feedback"

urlpatterns = [
    path("suggestions/", views.suggestion_list_view, name="list"),
    path("suggestions/nouvelle/", views.suggestion_create_view, name="create"),
    path("suggestions/<int:pk>/", views.suggestion_detail_view, name="detail"),
    path("suggestions/<int:pk>/vote/", views.vote_suggestion_view, name="vote"),
    path("suggestions/<int:pk>/statut/", views.change_status_view, name="change_status"),
    path("suggestions/<int:pk>/groupe/", views.move_suggestion_group_view, name="move_group"),
    path("priorites/", views.priority_ranking_view, name="priorities"),
    path("sentiments/", views.sentiment_overview_view, name="sentiments"),
    path("groupes/", views.groups_list_view, name="groups"),
    path("groupes/fusionner/", views.merge_groups_view, name="merge_groups"),
    path("groupes/recalculer/", views.run_recluster_view, name="recluster"),
    path("groupes/<int:group_id>/renommer/", views.rename_group_view, name="rename_group"),
]
