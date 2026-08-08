"""Seeds a demo client company ("Acme Corp") for showcasing Oorigoo:
one organization, 8 internal teams, ~300 synthetic employees (a handful
marked as new hires), a manager per team, and one admin login.

Idempotent: if any organization already exists, it does nothing and
prints how to log in instead of re-seeding on top of real data.

Run with: python -m app.seed_demo
"""
from __future__ import annotations

import random

from app.core.schemas import CreateUserRequest, EmployeeStatus, UserRole
from app.services import bi_engine, company, workforce_generator

ADMIN_EMAIL = "admin@acmecorp.com"
ADMIN_PASSWORD = "Admin123!"

TEAMS = [
    ("Engineering", "ENG", ["Software Engineer", "QA Engineer", "DevOps Engineer", "Engineering Manager"]),
    ("Sales", "SAL", ["Sales Development Rep", "Account Executive", "Sales Manager"]),
    ("Marketing", "MKT", ["Marketing Manager", "Content Specialist", "SEO Analyst"]),
    ("HR", "HR", ["HR Manager", "Recruiter", "People Operations Specialist"]),
    ("Finance", "FIN", ["Financial Analyst", "Accountant", "FP&A Manager"]),
    ("Customer Support", "SUP", ["Support Specialist", "Support Team Lead", "Customer Success Manager"]),
    ("Legal", "LEG", ["Legal Counsel", "Contracts Specialist"]),
    ("Operations", "OPS", ["Operations Manager", "Process Analyst", "Vendor Coordinator"]),
]

FIRST_NAMES = [
    "James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael", "Linda", "David", "Elizabeth",
    "William", "Barbara", "Richard", "Susan", "Joseph", "Jessica", "Thomas", "Sarah", "Charles", "Karen",
    "Daniel", "Nancy", "Matthew", "Lisa", "Anthony", "Betty", "Priya", "Wei", "Fatima", "Carlos",
    "Aiden", "Olivia", "Noah", "Emma", "Liam", "Ava", "Sofia", "Mateo", "Amara", "Kenji",
]
LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis", "Rodriguez", "Martinez",
    "Hernandez", "Lopez", "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Martin",
    "Lee", "Perez", "Thompson", "White", "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson",
    "Patel", "Kim", "Nguyen", "Khan", "Silva",
]


def _random_name(rng: random.Random) -> str:
    return f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"


def seed() -> None:
    if company.list_organizations():
        print("An organization already exists -- skipping seed to avoid overwriting real data.")
        print(f"Log in at /login with an existing account, e.g. {ADMIN_EMAIL} if this was seeded before.")
        return

    rng = random.Random(42)  # deterministic demo data

    org = company.create_organization("Acme Corp", domain="acmecorp.com")
    print(f"Created organization: {org.name} ({org.id})")

    admin = company.create_user(
        org.id,
        CreateUserRequest(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, full_name="Alex Morgan", role=UserRole.ADMIN),
    )
    print(f"Created admin user: {admin.email} / {ADMIN_PASSWORD}  <-- change this password after first login")

    total_employees = 0
    new_hire_pool: list[str] = []

    for name, code, titles in TEAMS:
        team = company.create_team(org.id, name, code)

        manager_name = _random_name(rng)
        manager_email = f"{manager_name.split()[0].lower()}.{manager_name.split()[1].lower()}@acmecorp.com"
        company.create_user(
            org.id,
            CreateUserRequest(
                email=manager_email, password="Manager123!", full_name=manager_name,
                role=UserRole.MANAGER, team_id=team.id,
            ),
        )

        team_size = rng.randint(30, 42)  # ~300 across 8 teams
        for _ in range(team_size):
            is_new_hire = rng.random() < 0.06  # ~6% new hires, realistic for an active company
            emp = company.create_employee(
                org.id,
                full_name=_random_name(rng),
                team_id=team.id,
                role_title=rng.choice(titles),
                status=EmployeeStatus.NEW_HIRE if is_new_hire else EmployeeStatus.ACTIVE,
            )
            total_employees += 1
            if is_new_hire:
                new_hire_pool.append(emp.id)

        print(f"  {name}: {team_size} employees (manager: {manager_name})")

    print(f"Total employees seeded: {total_employees} ({len(new_hire_pool)} marked as new hires)")

    # Pre-generate one onboarding workforce so the showcase has real data to click into immediately.
    if new_hire_pool:
        sample_employee = company.get_employee(new_hire_pool[0])
        sample_team = company.get_team(sample_employee.team_id) if sample_employee.team_id else None
        role_text = (
            f"# {sample_employee.role_title}\n\n"
            f"## Responsibilities\n- Perform the core duties of a {sample_employee.role_title} at Acme Corp\n"
            f"- Collaborate with the {sample_team.name if sample_team else 'assigned'} team on shared goals\n"
        )
        role = bi_engine.analyze_document(f"{sample_employee.full_name} onboarding", role_text)
        team = workforce_generator.generate_workforce(role)
        company.assign_workforce_to_employee(sample_employee.id, team.id)
        print(f"Pre-generated onboarding workforce for {sample_employee.full_name}: {team.name}")

    print("\nDone. Log in at the frontend with:")
    print(f"  email:    {ADMIN_EMAIL}")
    print(f"  password: {ADMIN_PASSWORD}")


if __name__ == "__main__":
    seed()
