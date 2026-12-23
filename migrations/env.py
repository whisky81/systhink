import os
from pathlib import Path

from alembic import context

from systhink.adapters.database import Base, make_engine

path = Path(context.config.attributes.get("db_path") or os.environ["SYSTHINK_DB"])
path.parent.mkdir(parents=True, exist_ok=True)

engine = make_engine(path)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
