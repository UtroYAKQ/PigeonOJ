from pathlib import Path
from runpy import run_path
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.database import engine
from app.models.inbox import Conversation, Message
from app.models.user import User

from .test_community import _user_headers
from .test_personal_practice_migration import _upgrade, migration_database as migration_database


MIGRATION = Path(__file__).resolve().parents[1] / "alembic/versions/0087_inbox_reply_idempotency.py"


@pytest.mark.asyncio
async def test_upgrade_preserves_old_messages_and_enforces_reference_invariants(client):
    await _user_headers(client, "migration-inbox-third@example.com")
    migration = run_path(str(MIGRATION))

    def apply(conn, direction):
        with Operations.context(MigrationContext.configure(conn)):
            migration[direction]()

    async with engine.begin() as conn:
        await conn.run_sync(apply, "downgrade")
        a, b, c = (await conn.scalars(select(User.id).order_by(User.id).limit(3))).all()
        first, second, original, foreign = uuid4(), uuid4(), uuid4(), uuid4()
        await conn.execute(insert(Conversation), [{"id": first, "a": a, "b": b}, {"id": second, "a": a, "b": c}])
        # Raw INSERT represents a legacy writer, which knows nothing about the new columns.
        for mid, cid, body in ((original, first, "keep me"), (foreign, second, "other thread")):
            await conn.execute(
                text(
                    "INSERT INTO messages (id, conversation_id, sender_id, content, image_keys) "
                    "VALUES (:id, :cid, :uid, :body, '[\"inbox/legacy\"]'::jsonb)"
                ),
                {"id": mid, "cid": cid, "uid": a, "body": body},
            )
        await conn.run_sync(apply, "upgrade")
        row = (
            await conn.execute(
                select(
                    Message.content,
                    Message.image_keys,
                    Message.client_message_id,
                    Message.request_fingerprint,
                    Message.reply_to_id,
                ).where(Message.id == original)
            )
        ).one()
        assert row == ("keep me", ["inbox/legacy"], None, None, None)
        token = uuid4()
        values = dict(
            conversation_id=first, sender_id=a, content="reply", client_message_id=token, request_fingerprint="a" * 64
        )
        await conn.execute(insert(Message).values(**values, reply_to_id=original))
        for invalid in (
            {**values, "conversation_id": second, "reply_to_id": foreign},
            {**values, "client_message_id": uuid4(), "reply_to_id": foreign},
            {**values, "client_message_id": uuid4(), "request_fingerprint": None},
        ):
            with pytest.raises(IntegrityError):
                async with conn.begin_nested():
                    await conn.execute(insert(Message).values(**invalid))


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_real_alembic_0086_to_0087_keeps_message_history(migration_database):
    """Use production Alembic CLI on a disposable database, not ORM-created schema."""
    _upgrade(migration_database, "0086_sandbox_languages")
    db_engine = create_async_engine(migration_database, poolclass=NullPool)
    a, b = sorted((uuid4(), uuid4()))
    cid, mid = uuid4(), uuid4()
    try:
        async with db_engine.begin() as conn:
            for uid, nickname in ((a, "发送人"), (b, "接收人")):
                await conn.execute(
                    text(
                        "INSERT INTO users (id, email, password, nickname) VALUES (:uid, :email, 'fixture', :nickname)"
                    ),
                    {"uid": uid, "email": f"{uid}@example.invalid", "nickname": nickname},
                )
            await conn.execute(
                text("INSERT INTO conversations (id, a, b) VALUES (:cid, :a, :b)"),
                {"cid": cid, "a": a, "b": b},
            )
            seq = await conn.scalar(
                text(
                    "INSERT INTO messages (id, conversation_id, sender_id, content, image_keys) "
                    "VALUES (:mid, :cid, :a, '旧私信', '[\"inbox/legacy\"]'::jsonb) RETURNING seq"
                ),
                {"mid": mid, "cid": cid, "a": a},
            )
            await conn.execute(
                text("UPDATE conversations SET last_seq=:seq WHERE id=:cid"),
                {"cid": cid, "seq": seq},
            )
            await conn.execute(
                text(
                    "INSERT INTO conversation_members (conversation_id, user_id, last_read) VALUES (:cid, :uid, :seq)"
                ),
                [{"cid": cid, "uid": a, "seq": seq}, {"cid": cid, "uid": b, "seq": 0}],
            )
        _upgrade(migration_database, "0087_inbox_reply_idempotency")
        async with db_engine.connect() as conn:
            legacy = await conn.execute(
                select(
                    Message.id,
                    Message.content,
                    Message.seq,
                    Message.image_keys,
                    Message.client_message_id,
                    Message.request_fingerprint,
                    Message.reply_to_id,
                )
            )
            assert legacy.one() == (mid, "旧私信", seq, ["inbox/legacy"], None, None, None)
            assert await conn.scalar(select(Conversation.last_seq).where(Conversation.id == cid)) == seq
            reads = await conn.execute(
                text("SELECT user_id, last_read FROM conversation_members WHERE conversation_id=:cid"),
                {"cid": cid},
            )
            assert dict(reads.all()) == {a: seq, b: 0}
    finally:
        await db_engine.dispose()
