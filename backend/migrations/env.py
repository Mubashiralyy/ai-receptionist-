from alembic import context
from backend.app.database import engine

with engine.connect() as connection:
    if connection.exec_driver_sql("select current_schema()").scalar() != "medicare":
        raise RuntimeError("Select the dedicated medicare schema before migration")
    connection.commit()
    context.configure(connection=connection, version_table_schema="medicare")
    with context.begin_transaction():
        context.run_migrations()
