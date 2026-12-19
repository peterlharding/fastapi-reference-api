"""Writing the audit log."""

from sqlalchemy.orm import Session

from app.models import ApplicationUser, AuditLog


def record(db: Session, actor: ApplicationUser, action: str, table: str, row_id: int | None,
           description: str = "") -> None:
    """Add an entry, which the caller commits with the change it describes.

    The description names the fields that changed, not their values: those would make the log a second copy of the
    database, kept for longer.
    """
    db.add(AuditLog(user_guid=str(actor.guid), username=actor.username, action=action, reference_type=table,
                    reference_id=row_id, description=description))
