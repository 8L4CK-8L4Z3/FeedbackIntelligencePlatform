from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrateur"
        HR_MANAGER = "HR_MANAGER", "Responsable RH"
        EMPLOYEE = "EMPLOYEE", "Employé"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.EMPLOYEE,
        db_index=True,
        verbose_name="Rôle",
    )
    employee_code = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
        null=True,
        verbose_name="Matricule",
    )
    department = models.CharField(
        max_length=120,
        blank=True,
        default="Général",
        verbose_name="Département",
    )

    class Meta:
        verbose_name = "Utilisateur"
        verbose_name_plural = "Utilisateurs"
        ordering = ["username"]

    def save(self, *args, **kwargs):
        if not self.employee_code:
            prefix = {
                self.Role.ADMIN: "ADM",
                self.Role.HR_MANAGER: "RH",
                self.Role.EMPLOYEE: "EMP",
            }.get(self.role, "EMP")
            base = User.objects.count() + 1
            candidate = f"{prefix}-{base:03d}"
            while User.objects.filter(employee_code=candidate).exclude(pk=self.pk).exists():
                base += 1
                candidate = f"{prefix}-{base:03d}"
            self.employee_code = candidate
        super().save(*args, **kwargs)

    @property
    def is_admin(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def is_hr_manager(self) -> bool:
        return self.role == self.Role.HR_MANAGER

    @property
    def is_hr_or_admin(self) -> bool:
        return self.role in (self.Role.ADMIN, self.Role.HR_MANAGER) or self.is_superuser

    @property
    def is_employee(self) -> bool:
        return self.role == self.Role.EMPLOYEE and not self.is_superuser

    def __str__(self) -> str:
        name = self.get_full_name() or self.username
        return f"{name} ({self.employee_code or self.get_role_display()})"
