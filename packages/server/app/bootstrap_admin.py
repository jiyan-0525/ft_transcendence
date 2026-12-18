"""One-time local bootstrap: python -m app.bootstrap_admin --email your@email."""
import argparse
from sqlalchemy import select
from app.database import SessionLocal
from app.account_security import revoke_sessions, invalidate_tokens
from app.models import AdminAudit, User


def main():
    parser = argparse.ArgumentParser(description='Create the first active administrator from an existing verified account.')
    parser.add_argument('--email', required=True)
    args = parser.parse_args()
    with SessionLocal() as db:
        # Shared PostgreSQL advisory lock covers concurrent bootstrap processes.
        from sqlalchemy import text
        db.execute(text('SELECT pg_advisory_xact_lock(73421029)'))
        if db.scalar(select(User.id).where(User.role == 'ADMIN', User.is_active.is_(True)).limit(1)):
            parser.error('An active administrator already exists. Use Administration to assign roles.')
        user = db.scalar(select(User).where(User.email == args.email.strip().lower()).with_for_update())
        if not user or not user.is_active or user.deleted_at is not None or not user.email_verified:
            parser.error('Use an existing active account with a verified email.')
        before = user.role
        user.role = 'ADMIN'
        revoke_sessions(db, user.id)
        invalidate_tokens(db, user.id)
        db.add(AdminAudit(actor_id=user.id, target_id=user.id, action='bootstrap_admin', changes={'before': before, 'after': 'ADMIN'}))
        db.commit()
    print('Administrator created. Sign out and sign in again to refresh the interface.')


if __name__ == '__main__':
    main()
