"""Engine/session factory + catalog sync. All DB access goes through here."""

from __future__ import annotations

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from peqh.catalog.registry import Catalog
from peqh.config import Settings
from peqh.storage.models import AuditDefinitionRow, Base


def make_engine(settings: Settings):
    if settings.database_url.startswith("sqlite:///"):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
    connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
    return create_engine(settings.database_url, connect_args=connect_args, future=True)


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


def init_db(engine) -> None:
    Base.metadata.create_all(bind=engine)


def sync_catalog(session_factory, catalog: Catalog) -> None:
    """Upsert audit definitions. A changed body under an existing version is refused
    here too (defense in depth behind the registry hash check)."""
    from peqh.errors import ValidationFailed

    with session_factory() as session:
        for definition in catalog.list_definitions():
            existing = session.scalar(
                select(AuditDefinitionRow).where(
                    AuditDefinitionRow.audit_key == definition.audit_key,
                    AuditDefinitionRow.version == definition.version,
                )
            )
            if existing is not None:
                if existing.definition_hash != definition.definition_hash:
                    raise ValidationFailed(
                        f"Audit '{definition.audit_key}' v{definition.version} changed without a version bump",
                        {"audit_key": definition.audit_key, "version": definition.version},
                    )
                continue
            session.add(
                AuditDefinitionRow(
                    audit_key=definition.audit_key,
                    version=definition.version,
                    definition_hash=definition.definition_hash,
                    payload=definition.to_dict(),
                )
            )
        session.commit()
