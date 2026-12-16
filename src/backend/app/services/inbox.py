"""Inbox operations scoped to the signed-in participant."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import RATE_LIMITED, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT, APIError
from app.core.redis import get_redis
from app.models.inbox import Message, SystemEvent
from app.models.user import User
from app.repositories.inbox import InboxRepository
from app.repositories.user import UserRepository
from app.schemas.community import AuthorBrief
from app.schemas.inbox import (
    Announcement,
    Counts,
    History,
    Letter,
    Location,
    Notice,
    Preferences,
    Send,
    SystemNotice,
    Thread,
)
from app.services.community import CommunityService
from app.utils.pagination import PaginatedResponse


def letter(row: Message) -> Letter:
    return Letter(
        id=row.id, sender_id=row.sender_id, content=None if row.removed else row.content, created_at=row.created_at
    )


def brief(user: User) -> AuthorBrief:
    if user.status not in ("active", "frozen"):
        return AuthorBrief(id=user.id, nickname="")
    return AuthorBrief.model_validate(user)


class InboxService:
    def __init__(self, db: AsyncSession, community: CommunityService) -> None:
        self.repo = InboxRepository(db)
        self.users = UserRepository(db)
        self.community = community

    async def preferences(self, uid: UUID) -> Preferences:
        row = await self.repo.settings(uid)
        return Preferences.model_validate(row) if row else Preferences()

    async def update(self, uid: UUID, body: Preferences) -> None:
        await self.repo.save(uid, body.model_dump())

    async def counts(self, uid: UUID) -> Counts:
        n, m, system = await self.repo.counts(uid)
        return Counts(interaction=n, private_message=m, system=system, total=n + m + system)

    async def notices(self, user: User, page: int, size: int, unread: bool) -> PaginatedResponse[Notice]:
        rows, total = await self.repo.notices(user.id, page, size, unread)
        authors = {u.id: brief(u) for u in await self.users.get_briefs(list({c.user_id for _, c in rows}))}
        targets = {}
        items = []
        for n, c in rows:
            item = Notice(id=n.id, kind=n.kind, read_at=n.read_at, created_at=n.created_at)
            items.append(item)
            key = (c.target_type, c.target_id)
            if key not in targets:
                try:
                    targets[key] = await self.community.visible_target(c, user)
                except APIError as exc:
                    if exc.http_status not in (403, 404):
                        raise
                    targets[key] = None
            target = targets[key]
            if not target or target.status != "published":
                continue
            if c.is_deleted:
                item.deleted = True
                continue
            item.title = target.title
            item.target_id = c.target_id
            item.problem_id = getattr(target, "problem_id", None)
            item.author = authors.get(c.user_id)
            item.content = c.content[:160]
            item.comment_id = c.id
        return PaginatedResponse(items=items, total=total, page=page, page_size=size)

    async def read(self, uid: UUID, nid: UUID | None) -> None:
        await self.repo.read(uid, nid)

    async def locate(self, user: User, cid: UUID) -> Location:
        row = await self.repo.comment(cid)
        if row is None or row.is_deleted or (await self.community.visible_target(row, user)).status != "published":
            raise APIError(RESOURCE_NOT_FOUND, "评论不存在", 404)
        top, reply = await self.repo.position(row)
        return Location(page=top // 10 + 1, parent_id=row.parent_id, reply_page=reply // 100 + 1)

    async def peer(self, uid: UUID, pid: UUID) -> User:
        peer = await self.users.get_by_id(pid)
        if uid == pid or not peer:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        return peer

    async def block(self, uid: UUID, pid: UUID, value: bool) -> None:
        await self.peer(uid, pid)
        await self.repo.block(uid, pid, value)

    async def blocks(self, uid: UUID) -> list[AuthorBrief]:
        return [brief(u) for u in await self.repo.blocks(uid)]

    async def send(self, uid: UUID, pid: UUID, body: Send) -> Letter:
        peer = await self.peer(uid, pid)
        if not await get_redis().set(f"inbox:send:{uid}", "1", nx=True, ex=1):
            raise APIError(RATE_LIMITED, "操作过于频繁，请稍后再试", 429)
        thread = await self.repo.conversation(uid, pid, lock=True)
        mode = (await self.preferences(pid)).receive
        followed = await self.repo.following(pid, uid)
        if (
            peer.status != "active"
            or mode == "none"
            or (mode == "following" and not followed)
            or await self.repo.blocked(uid, pid)
            or await self.repo.blocked(pid, uid)
        ):
            raise APIError(RESOURCE_STATE_CONFLICT, "当前无法向该用户发送私信", 409)
        if not followed and not await self.repo.sent(thread.id, pid, 1) and await self.repo.sent(thread.id, uid, 3):
            raise APIError(RESOURCE_STATE_CONFLICT, "请等待对方回复后再发送", 409)
        return letter(await self.repo.send(thread, uid, body.content))

    async def threads(self, uid: UUID, page: int, size: int) -> PaginatedResponse[Thread]:
        rows, total = await self.repo.threads(uid, page, size)
        items = [Thread(peer=brief(u), latest=letter(m), unread=n) for u, m, n in rows]
        return PaginatedResponse(items=items, total=total, page=page, page_size=size)

    async def history(self, uid: UUID, pid: UUID, after: UUID | None, before: UUID | None) -> History:
        peer = await self.peer(uid, pid)
        thread = await self.repo.conversation(uid, pid)
        if not thread and peer.status not in ("active", "frozen"):
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        rows = await self.repo.history(thread.id, after, before) if thread else []
        return History(peer=brief(peer), blocked=await self.repo.blocked(uid, pid), items=[letter(m) for m in rows])

    async def mark(self, uid: UUID, mid: UUID) -> None:
        await self.repo.mark(uid, mid)

    async def publish(self, admin: User, body: Announcement) -> None:
        event = SystemEvent(kind="system_notice", publisher_id=admin.id, title=body.title, content=body.content)
        await self.repo.broadcast(event, ("active", "frozen"))

    async def system_page(self, uid: UUID, page: int, size: int, unread: bool) -> PaginatedResponse[SystemNotice]:
        rows, total = await self.repo.system_page(uid, page, size, unread)
        items = [
            SystemNotice(
                id=e.id,
                kind=e.kind,
                title=e.title,
                content=e.content,
                team_id=e.team_id,
                report_type=e.report_type,
                created_at=e.created_at,
                read_at=read_at,
            )
            for e, read_at in rows
        ]
        return PaginatedResponse(items=items, total=total, page=page, page_size=size)

    async def read_system(self, uid: UUID, nid: UUID | None) -> None:
        await self.repo.read_system(uid, nid)
