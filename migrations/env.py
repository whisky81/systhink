import os
from pathlib import Path

import sqlalchemy as sa
from alembic import context

from systhink.adapters.database import make_engine, metadata
from systhink.web.main import database_of

# Migration đi thẳng tới Postgres. Cổng qua PgBouncer hợp với app, không hợp với việc đổi bảng.
direct = os.environ.get("DATABASE_URL_UNPOOLED")
target = context.config.attributes.get("database") or direct or database_of(os.environ)
if isinstance(target, Path):
    target.parent.mkdir(parents=True, exist_ok=True)

engine = make_engine(target)
try:
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=metadata,
            render_as_batch=True,
            # SQLite cũng đổi bảng trong transaction được, chỉ là Alembic mặc định không dùng.
            transactional_ddl=True,
        )
        with context.begin_transaction():
            if engine.dialect.name == "postgresql":
                # Hai lần deploy cùng lúc thì lần sau đợi lần trước.
                connection.execute(sa.text("SELECT pg_advisory_xact_lock(1)"))
            context.run_migrations()
finally:
    engine.dispose()
