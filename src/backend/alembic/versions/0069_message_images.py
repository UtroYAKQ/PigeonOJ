"""Convert existing text to literal Markdown and attach private image keys."""

import re
import string

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0069"
down_revision = "0068"


def upgrade():
    op.add_column("messages", sa.Column("image_keys", JSONB(), nullable=False, server_default="[]"))
    # Escape original punctuation once so previously literal markup remains literal.
    db = op.get_bind()
    punctuation = re.compile("[" + re.escape(string.punctuation) + "]")
    last = 0
    while True:
        rows = db.execute(
            sa.text("SELECT seq, content FROM messages WHERE seq > :last ORDER BY seq LIMIT 500"), {"last": last}
        ).all()
        if not rows:
            break
        updates = []
        for seq, content in rows:
            escaped = punctuation.sub(lambda m: chr(92) + m.group(), content)
            if escaped != content:
                updates.append({"seq": seq, "content": escaped})
        if updates:
            db.execute(sa.text("UPDATE messages SET content=:content WHERE seq=:seq"), updates)
        last = rows[-1].seq


def downgrade():
    op.drop_column("messages", "image_keys")
