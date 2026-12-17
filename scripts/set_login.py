"""Create your login, or reset its password.

Run from the project folder: python -m scripts.set_login
With Docker: docker compose run --rm site python -m scripts.set_login
"""

from __future__ import annotations

import sys
from getpass import getpass

from app.auth import MIN_PASSWORD, Accounts
from app.config import load_settings
from app.db import Database


def main() -> int:
    accounts = Accounts(Database(load_settings().database))
    creating = not accounts.exist()
    username = input("Choose a username: " if creating else "Username: ").strip()
    if not username:
        print("The username can't be empty.")
        return 1
    password = getpass("New password (hidden as you type): ")
    if len(password) < MIN_PASSWORD:
        print(f"Use at least {MIN_PASSWORD} characters.")
        return 1
    if getpass("Same password again: ") != password:
        print("Those didn't match. Nothing was changed.")
        return 1

    if creating:
        accounts.create(username, password)
        print("Account created. You can sign in now.")
    elif accounts.reset_password(username, password):
        print("Password changed. Any open sessions were signed out.")
    else:
        print("No account has that username. Adding more accounts isn't supported yet.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
