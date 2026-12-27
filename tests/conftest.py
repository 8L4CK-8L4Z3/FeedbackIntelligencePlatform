import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.feedback.models import PriorityConfig, Theme


@pytest.fixture
def admin_user(db):
    user = User.objects.create_user(
        username="test_admin",
        password="Password123!",
        email="admin@test.local",
        role=User.Role.ADMIN,
        employee_code="ADM-T01",
        is_superuser=True,
        is_staff=True,
    )
    return user


@pytest.fixture
def hr_user(db):
    user = User.objects.create_user(
        username="test_rh",
        password="Password123!",
        email="rh@test.local",
        role=User.Role.HR_MANAGER,
        employee_code="RH-T01",
    )
    return user


@pytest.fixture
def employee_user(db):
    user = User.objects.create_user(
        username="test_emp",
        password="Password123!",
        email="emp@test.local",
        role=User.Role.EMPLOYEE,
        employee_code="EMP-T01",
    )
    return user


@pytest.fixture
def other_employee(db):
    user = User.objects.create_user(
        username="test_emp2",
        password="Password123!",
        email="emp2@test.local",
        role=User.Role.EMPLOYEE,
        employee_code="EMP-T02",
    )
    return user


@pytest.fixture
def theme_teletravail(db):
    return Theme.objects.create(name="Conditions de travail", description="Télétravail", color="#0891B2")


@pytest.fixture
def theme_outils(db):
    return Theme.objects.create(name="Outils numériques", description="IT", color="#2563EB")


@pytest.fixture
def priority_config(db):
    return PriorityConfig.get_solo()


@pytest.fixture
def base_time():
    return timezone.now()
