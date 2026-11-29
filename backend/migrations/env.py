from alembic import context

from app.database import engine
from app.runtime_models import RuntimeBase


def managed_only(name, type_, parents):
    return type_ != "table" or name.startswith("ix_")


if context.is_offline_mode():
    context.configure(url=engine.url, target_metadata=RuntimeBase.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=RuntimeBase.metadata, include_name=managed_only)
        with context.begin_transaction():
            context.run_migrations()
