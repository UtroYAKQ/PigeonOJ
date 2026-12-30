from hashlib import sha256
from uuid import UUID

from sqlalchemy import and_, case, delete, func, literal, or_, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased

from app.models.community import Comment
from app.models.inbox import (
    Block,
    Conversation,
    InboxSettings,
    Member,
    Message,
    Notification,
    SystemEvent,
    SystemReceipt,
)
from app.models.user import User, UserFollow
from app.utils.datetime import utcnow


class InboxRepository:
    def __init__(self, db):
        self.db = db

    async def settings(self, uid):
        return await self.db.get(InboxSettings, uid)

    async def save(self, uid, values):
        await self.db.execute(
            insert(InboxSettings)
            .values(user_id=uid, **values)
            .on_conflict_do_update(index_elements=["user_id"], set_=values)
        )

    async def blocked(self, uid, peer):
        return await self.db.get(Block, (uid, peer)) is not None

    async def following(self, uid, peer):
        return (
            await self.db.scalar(
                select(UserFollow.follower_id).where(UserFollow.follower_id == uid, UserFollow.followee_id == peer)
            )
            is not None
        )

    async def block(self, uid, peer, value):
        if value:
            await self.db.execute(insert(Block).values(user_id=uid, peer_id=peer).on_conflict_do_nothing())
        else:
            await self.db.execute(delete(Block).where(Block.user_id == uid, Block.peer_id == peer))

    async def blocks(self, uid):
        return (
            await self.db.scalars(
                select(User).join(Block, Block.peer_id == User.id).where(Block.user_id == uid).order_by(User.nickname)
            )
        ).all()

    async def notify(self, uid, cid, kind):
        self.db.add(Notification(user_id=uid, comment_id=cid, kind=kind))

    async def notices(self, uid, page, size, unread):
        filters = [Notification.user_id == uid]
        if unread:
            filters.append(Notification.read_at.is_(None))
        total = await self.db.scalar(select(func.count(Notification.id)).where(*filters))
        rows = await self.db.execute(
            select(Notification, Comment)
            .join(Comment, Comment.id == Notification.comment_id)
            .where(*filters)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
        return rows.all(), total

    async def read(self, uid, nid):
        stmt = update(Notification).where(Notification.user_id == uid, Notification.read_at.is_(None))
        if nid is not None:
            stmt = stmt.where(Notification.id == nid)
        await self.db.execute(stmt.values(read_at=utcnow()))

    async def comment(self, cid):
        return await self.db.get(Comment, cid)

    async def position(self, row):
        top = await self.db.get(Comment, row.parent_id) if row.parent_id else row
        reply = aliased(Comment)
        visible = or_(
            ~Comment.is_deleted, select(reply.id).where(reply.parent_id == Comment.id, ~reply.is_deleted).exists()
        )

        def preceding(c):
            return tuple_(Comment.created_at, Comment.id) < tuple_(c.created_at, c.id)

        index = await self.db.scalar(
            select(func.count(Comment.id)).where(
                Comment.target_type == top.target_type,
                Comment.target_id == top.target_id,
                Comment.parent_id.is_(None),
                visible,
                preceding(top),
            )
        )
        offset = 0
        if row.parent_id:
            offset = await self.db.scalar(
                select(func.count(Comment.id)).where(
                    Comment.parent_id == row.parent_id, ~Comment.is_deleted, preceding(row)
                )
            )
        return index, offset

    @staticmethod
    def incoming(uid):
        return and_(
            Message.conversation_id == Member.conversation_id,
            Message.seq > Member.last_read,
            Message.sender_id != uid,
            ~Message.removed,
        )

    async def counts(self, uid):
        n = await self.db.scalar(
            select(func.count(Notification.id)).where(Notification.user_id == uid, Notification.read_at.is_(None))
        )
        m = await self.db.scalar(
            select(func.count(Message.id))
            .select_from(Member)
            .join(Message, self.incoming(uid))
            .where(Member.user_id == uid)
        )
        system = await self.db.scalar(
            select(func.count(SystemReceipt.event_id)).where(
                SystemReceipt.user_id == uid, SystemReceipt.read_at.is_(None)
            )
        )
        return n, m, system

    async def conversation(self, uid, peer, *, lock=False):
        a, b = sorted((uid, peer))
        stmt = select(Conversation).where(Conversation.a == a, Conversation.b == b)
        if lock:
            await self.db.execute(insert(Conversation).values(a=a, b=b).on_conflict_do_nothing())
            stmt = stmt.with_for_update()
        return await self.db.scalar(stmt)

    async def waiting_reply(self, cid, uid, peer):
        # Probe only the first reply and third outgoing message, including moderated rows.
        followed = select(UserFollow.follower_id).where(
            UserFollow.follower_id == peer, UserFollow.followee_id == uid
        ).exists()
        messages = select(Message.id).where(Message.conversation_id == cid)
        replied = messages.where(Message.sender_id == peer).exists()
        third = messages.where(Message.sender_id == uid).offset(2).exists()
        return await self.db.scalar(select(and_(~followed, ~replied, third)))

    async def lock_client_send(self, uid: UUID, client_id: UUID) -> None:
        # Serialize the same logical request across API workers and even different
        # peers. A hash collision only serializes unrelated requests; identity is
        # still verified using the exact (sender_id, client_message_id) pair.
        key = int.from_bytes(sha256(b"inbox:send:" + uid.bytes + client_id.bytes).digest()[:8], "big", signed=True)
        await self.db.execute(select(func.pg_advisory_xact_lock(key)))

    async def sent_message(self, uid, client_id):
        return await self.db.scalar(
            select(Message).where(Message.sender_id == uid, Message.client_message_id == client_id)
        )

    async def reply_message(self, cid, mid):
        return await self.db.scalar(
            select(Message).where(Message.conversation_id == cid, Message.id == mid, ~Message.removed)
        )

    async def replies(self, rows):
        pairs = {(row.conversation_id, row.reply_to_id) for row in rows if row.reply_to_id and not row.removed}
        if not pairs:
            return {}
        quoted = await self.db.scalars(
            select(Message).where(tuple_(Message.conversation_id, Message.id).in_(pairs), ~Message.removed)
        )
        return {(row.conversation_id, row.id): row for row in quoted}

    async def send(self, thread, uid, content, image_keys, *, client_id=None, fingerprint=None, reply_to_id=None):
        if not thread.last_seq:
            self.db.add_all([Member(conversation_id=thread.id, user_id=u) for u in (thread.a, thread.b)])
        row = Message(
            conversation_id=thread.id,
            sender_id=uid,
            content=content,
            image_keys=image_keys,
            client_message_id=client_id,
            request_fingerprint=fingerprint,
            reply_to_id=reply_to_id,
        )
        self.db.add(row)
        await self.db.flush()
        thread.last_seq = row.seq
        return row

    async def threads(self, uid, page, size):
        other = case((Conversation.a == uid, Conversation.b), else_=Conversation.a)
        unread = select(func.count(Message.id)).where(self.incoming(uid)).correlate(Member).scalar_subquery()
        stmt = (
            select(User, Message, unread)
            .select_from(Member)
            .join(Conversation, Conversation.id == Member.conversation_id)
            .join(User, User.id == other)
            .join(Message, Message.seq == Conversation.last_seq)
            .where(Member.user_id == uid)
            .order_by(Conversation.last_seq.desc())
        )
        total = await self.db.scalar(select(func.count(Member.user_id)).where(Member.user_id == uid))
        return (await self.db.execute(stmt.offset((page - 1) * size).limit(size))).all(), total

    async def participant_message(self, uid, mid):
        return await self.db.scalar(
            select(Message)
            .join(Member,Member.conversation_id==Message.conversation_id)
            .where(Member.user_id==uid, Message.id==mid)
        )

    async def history(self, cid, after, before):
        stmt = select(Message).where(Message.conversation_id == cid)
        if after or before:
            cursor = (
                select(Message.seq)
                .where(Message.id == (after or before), Message.conversation_id == cid)
                .scalar_subquery()
            )
            stmt = stmt.where(Message.seq > cursor if after else Message.seq < cursor)
        rows = list(await self.db.scalars(stmt.order_by(Message.seq if after else Message.seq.desc()).limit(50)))
        return rows if after else rows[::-1]

    async def mark(self, uid, mid):
        row = await self.participant_message(uid,mid)
        if row:
            await self.db.execute(
                update(Member)
                .where(Member.user_id == uid, Member.conversation_id == row.conversation_id, Member.last_read < row.seq)
                .values(last_read=row.seq)
            )

    async def deliver(self, uid, event: SystemEvent) -> None:
        await self.deliver_many({uid}, event)

    async def deliver_many(self, recipients: set[UUID], event: SystemEvent) -> None:
        if not recipients:
            return
        self.db.add(event)
        await self.db.flush()
        await self.db.execute(insert(SystemReceipt), [
            {"user_id": uid, "event_id": event.id} for uid in recipients
        ])

    async def broadcast(self, event: SystemEvent, statuses: tuple[str, ...]) -> None:
        self.db.add(event)
        await self.db.flush()
        recipients = select(User.id, literal(event.id)).where(User.status.in_(statuses))
        await self.db.execute(insert(SystemReceipt).from_select(["user_id", "event_id"], recipients))

    async def system_page(self, uid, page, size, unread):
        filters = [SystemReceipt.user_id == uid]
        if unread:
            filters.append(SystemReceipt.read_at.is_(None))
        total = await self.db.scalar(select(func.count(SystemReceipt.event_id)).where(*filters))
        stmt = (
            select(SystemEvent, SystemReceipt.read_at)
            .join(SystemReceipt, SystemReceipt.event_id == SystemEvent.id)
            .where(*filters)
            .order_by(SystemEvent.created_at.desc(), SystemEvent.id.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
        return (await self.db.execute(stmt)).all(), total

    async def read_system(self, uid, nid):
        stmt = update(SystemReceipt).where(SystemReceipt.user_id == uid, SystemReceipt.read_at.is_(None))
        if nid is not None:
            stmt = stmt.where(SystemReceipt.event_id == nid)
        await self.db.execute(stmt.values(read_at=utcnow()))
