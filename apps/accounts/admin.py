from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "employee_code", "email", "first_name", "last_name", "role", "department", "is_active")
    list_filter = ("role", "department", "is_active")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Informations internes", {"fields": ("role", "employee_code", "department")}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ("Informations internes", {"fields": ("role", "employee_code", "department")}),
    )
