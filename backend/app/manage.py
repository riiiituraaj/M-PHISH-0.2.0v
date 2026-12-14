"""Local operator commands; passwords are read without terminal echo."""

import argparse
import getpass
import json
import time
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from .contracts import RegistrationCredentials
from .core import security as auth
from .core import storage as db


def create_account(credentials: RegistrationCredentials, *, administrator: bool = False):
    """Local operator provisioning. Public registration is controlled separately."""
    with db.transaction() as conn:
        conn.execute(
            db.users.insert().values(
                id=str(uuid4()),
                email=credentials.email.lower(),
                password_hash=auth.password_hash.hash(credentials.password),
                role="admin" if administrator else "user",
                settings=json.dumps(auth.DEFAULT_SETTINGS),
                created_at=time.time(),
            )
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["create-admin", "create-user", "retention"])
    parser.add_argument("--email")
    args = parser.parse_args()
    if args.command == "retention":
        print(json.dumps({"deleted_jobs": db.purge_expired()}))
        return
    if not args.email:
        parser.error("--email is required")
    password = getpass.getpass("New account password (12 to 128 characters): ")
    if password != getpass.getpass("Confirm password: "):
        parser.error("Passwords do not match")
    try:
        account = RegistrationCredentials(email=args.email, password=password)
        create_account(account, administrator=args.command == "create-admin")
    except ValidationError:
        parser.error("Check the email address and password length")
    except IntegrityError:
        parser.error("Account creation failed. Check whether this address is already in use.")
    print("Account created. No credentials were printed.")


if __name__ == "__main__":
    main()
