"""Make a registered account an administrator: ``python -m app.make_admin EMAIL``.

This needs access to the server, so nobody can become an administrator just by
registering with a particular address.
"""
import sys

from sqlalchemy import select

from .db import Profile, audit, session_for


def make_admin(email: str) -> bool:
    with session_for(None) as db:
        user = db.scalar(select(Profile).where(Profile.email == email.strip().lower()))
        if user is None:
            return False
        user.role = "admin"
        audit(db, "user.updated", "profile", user.id, role="admin", via="command line")
        db.commit()
    return True


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.make_admin EMAIL")
    if not make_admin(sys.argv[1]):
        sys.exit("No account has this email. Register it in the app first.")
    print("Done. This account is now an administrator.")
