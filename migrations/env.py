from alembic import context

from app.db import Base, connect


def migrate(connection):
    context.configure(
        connection=connection, target_metadata=Base.metadata, compare_type=True
    )
    with context.begin_transaction():
        context.run_migrations()


provided = context.config.attributes.get("connection")
if provided is not None:
    migrate(provided)
else:
    engine = connect()
    try:
        with engine.connect() as connection:
            migrate(connection)
    finally:
        engine.dispose()
