from pathlib import Path
from runpy import run_path
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from app.core.database import engine
from app.models.admin import Report
from app.models.inbox import Conversation, Message, SystemEvent, SystemReceipt
from app.models.user import User

MIGRATION = Path(__file__).resolve().parents[1] / "alembic/versions/0072_remove_message_reports.py"


@pytest.mark.asyncio
async def test_upgrade_removes_only_private_message_report_records():
    migration = run_path(str(MIGRATION))

    def apply(conn, direction):
        with Operations.context(MigrationContext.configure(conn)):
            migration[direction]()

    async with engine.begin() as conn:
        # Test fixtures use the current models. Drop the constraint to seed historical rows.
        await conn.run_sync(apply, "downgrade")
        a, b = (await conn.scalars(select(User.id).order_by(User.id).limit(2))).all()
        conversation_id, message_id = uuid4(), uuid4()
        await conn.execute(insert(Conversation).values(id=conversation_id, a=a, b=b))
        await conn.execute(
            insert(Message).values(
                id=message_id,
                conversation_id=conversation_id,
                sender_id=a,
                content="keep me",
                image_keys=["private/image"],
                removed=True,
            ),
        )

        dm_report, pending_dm, comment_report = uuid4(), uuid4(), uuid4()
        await conn.execute(
            insert(Report),
            [
                dict(
                    id=dm_report,
                    reporter_id=b,
                    target_id=message_id,
                    target_type="message",
                    reason="legacy",
                    status="handled",
                ),
                dict(
                    id=pending_dm,
                    reporter_id=b,
                    target_id=message_id,
                    target_type="message",
                    reason="legacy",
                    status="pending",
                ),
                dict(
                    id=comment_report,
                    reporter_id=b,
                    target_id=uuid4(),
                    target_type="comment",
                    reason="keep",
                    status="ignored",
                ),
            ],
        )
        dm_notice, comment_notice, general_notice = uuid4(), uuid4(), uuid4()
        await conn.execute(
            insert(SystemEvent),
            [
                dict(id=dm_notice, source_id=dm_report, kind="report_handled", report_type="message"),
                dict(id=comment_notice, source_id=comment_report, kind="report_ignored", report_type="comment"),
                dict(id=general_notice, source_id=None, kind="system_notice", report_type=None),
            ],
        )
        await conn.execute(
            insert(SystemReceipt), [dict(user_id=b, event_id=e) for e in (dm_notice, comment_notice, general_notice)]
        )

        await conn.run_sync(apply, "upgrade")
        assert (await conn.scalars(select(Report.id))).all() == [comment_report]
        assert set(await conn.scalars(select(SystemEvent.id))) == {comment_notice, general_notice}
        assert set(await conn.scalars(select(SystemReceipt.event_id))) == {comment_notice, general_notice}
        assert (await conn.scalars(select(Conversation.id))).all() == [conversation_id]
        assert (
            await conn.execute(
                select(Message.content, Message.image_keys, Message.removed).where(Message.id == message_id)
            )
        ).one() == ("keep me", ["private/image"], True)

        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await conn.execute(
                    insert(Report).values(
                        reporter_id=b,
                        target_type="message",
                        target_id=message_id,
                        reason="stale client",
                    ),
                )
