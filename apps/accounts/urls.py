from django.urls import path

from apps.accounts import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("administration/", views.administration_view, name="administration"),
    path("administration/utilisateurs/<int:user_id>/role/", views.update_user_role_view, name="update_user_role"),
    path("administration/themes/nouveau/", views.create_or_update_theme_view, name="create_theme"),
    path("administration/themes/<int:theme_id>/modifier/", views.create_or_update_theme_view, name="update_theme"),
    path("administration/themes/<int:theme_id>/toggle/", views.toggle_theme_view, name="toggle_theme"),
    path("administration/config/", views.update_priority_config_view, name="update_priority_config"),
]
