from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.execute("ALTER TABLE outbox_events ADD COLUMN correlation_id TEXT")


def downgrade():
    raise RuntimeError("Dropping trace data is disabled")
