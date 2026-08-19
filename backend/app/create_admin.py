"""One-time bootstrap: creates a real organization and its first admin
user, so a fresh install has a way to log in at all. app.routers.
auth_router deliberately has no public self-registration endpoint (a
company's internal tool shouldn't let anyone sign themselves up) -- this
CLI script is the one bootstrap path.

Unlike the seed_demo.py this replaces, it creates nothing but what you
tell it to: no fake organization name, no synthetic employees or teams,
no example data. Everything the app shows you after this is real data
you (or your team) enter through the product itself.

Usage:
    python -m app.create_admin --org "Your Company" --domain yourcompany.com \\
        --email admin@yourcompany.com --password "a-real-password" --name "Your Name"
"""
from __future__ import annotations

import argparse
import sys

from pydantic import ValidationError

from app.core.schemas import CreateUserRequest, UserRole
from app.services import company


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--org", required=True, help="Your organization's real name")
    parser.add_argument("--domain", default="", help="Your organization's domain (optional)")
    parser.add_argument("--email", required=True, help="Admin account email")
    parser.add_argument("--password", required=True, help="Admin account password (min 8 chars, upper+lower+digit)")
    parser.add_argument("--name", required=True, help="Admin account full name")
    args = parser.parse_args()

    try:
        body = CreateUserRequest(email=args.email, password=args.password, full_name=args.name, role=UserRole.ADMIN)
    except ValidationError as exc:
        print(f"Invalid admin account details:\n{exc}", file=sys.stderr)
        raise SystemExit(1)

    org = company.create_organization(args.org, domain=args.domain)
    user = company.create_user(org.id, body)
    print(f"Created organization '{org.name}' ({org.id}) and admin user '{user.email}' ({user.id}).")
    print("Log in with the email and password you provided.")


if __name__ == "__main__":
    main()
