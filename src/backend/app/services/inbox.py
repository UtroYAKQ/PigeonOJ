"""Inbox operations scoped to the signed-in participant."""

import json
from hashlib import sha256
from uuid import UUID

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    PARAM_FORMAT_INVALID,
    RATE_LIMITED,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
    APIError,
)
from app.core.redis import get_redis
from app.models.inbox import Message, SystemEvent
from app.models.user import User
from app.repositories.follow import UserFollowRepository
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
    ReplyPreview,
    Send,
    SystemNotice,
    Thread,
)
from app.services.community import CommunityService
from app.services.file import FileService
from app.services.roles import RoleService
from app.utils.pagination import PaginatedResponse


def letter(row: Message, quoted: Message | None = None) -> Letter:
    reply = None
    if not row.removed and quoted is not None and not quoted.removed:
        reply = ReplyPreview(
            id=quoted.id,
            sender_id=quoted.sender_id,
            content=quoted.content,
            image_count=len(quoted.image_keys),
        )
    return Letter(
        image_count=0 if row.removed else len(row.image_keys),
        id=row.id,
        sender_id=row.sender_id,
        content=None if row.removed else row.content,
        created_at=row.created_at,
        client_message_id=row.client_message_id,
        reply_to=reply,
    )


def brief(user: User) -> AuthorBrief:
    if user.status not in ("active", "frozen"):
        return AuthorBrief(id=user.id, nickname="")
    return AuthorBrief.model_validate(user)


class InboxService:
    def __init__(self, db: AsyncSession, community: CommunityService, files: FileService) -> None:
        self.files = files
        self.follows = UserFollowRepository(db)
        self.repo = InboxRepository(db)
        self.users = UserRepository(db)
        self.roles = RoleService(db)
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

    async def _send_fingerprint(self, pid: UUID, body: Send, images: list[UploadFile]) -> str:
        payload = (
            str(pid),
            body.content,
            str(body.reply_to_id) if body.reply_to_id else None,
            [await self.files.private_image_fingerprint(file) for file in images],
        )
        return sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()

    async def send(self, uid: UUID, pid: UUID, body: Send, images: list[UploadFile]) -> Letter:
        peer = await self.peer(uid, pid)
        fingerprint = None
        if body.client_message_id is not None:
            await self.repo.lock_client_send(uid, body.client_message_id)
            existing = await self.repo.sent_message(uid, body.client_message_id)
            if existing is not None:
                # A completed logical send may be replayed even after a 429,
                # block or waiting-reply transition. It never inserts or uploads.
                thread = await self.repo.conversation(uid, pid)
                if (
                    not thread
                    or existing.conversation_id != thread.id
                    or existing.request_fingerprint != await self._send_fingerprint(pid, body, images)
                ):
                    raise APIError(RESOURCE_STATE_CONFLICT, "消息发送标识已被其他请求使用", 409)
                quoted = await self.repo.replies([existing])
                return letter(existing, quoted.get((existing.conversation_id, existing.reply_to_id)))
        if not await get_redis().set(f"inbox:send:{uid}", "1", nx=True, ex=1):
            raise APIError(RATE_LIMITED, "操作过于频繁，请稍后再试", 429)
        thread = await self.repo.conversation(uid, pid, lock=True)
        mode = (await self.preferences(pid)).receive
        if (
            peer.status != "active"
            or mode == "none"
            or (mode == "following" and not await self.repo.following(pid, uid))
            or await self.repo.blocked(uid, pid)
            or await self.repo.blocked(pid, uid)
        ):
            raise APIError(RESOURCE_STATE_CONFLICT, "当前无法向该用户发送私信", 409)
        if await self.repo.waiting_reply(thread.id, uid, pid):
            raise APIError(RESOURCE_STATE_CONFLICT, "请等待对方回复后再发送", 409)
        if len(images) > 4 or any(f"![image](attachment:{i})" not in body.content for i in range(len(images))):
            raise APIError(PARAM_FORMAT_INVALID, "参数格式不正确", 400)
        quoted = None
        if body.reply_to_id is not None:
            quoted = await self.repo.reply_message(thread.id, body.reply_to_id)
            if quoted is None:
                # The same response for a foreign, missing or removed message.
                raise APIError(RESOURCE_NOT_FOUND, "引用消息不存在", 404)
        if body.client_message_id is not None:
            fingerprint = await self._send_fingerprint(pid, body, images)
        keys = [await self.files.store_private_image(uid, file) for file in images]
        row = await self.repo.send(
            thread,
            uid,
            body.content,
            keys,
            client_id=body.client_message_id,
            fingerprint=fingerprint,
            reply_to_id=body.reply_to_id,
        )
        return letter(row, quoted)

    async def image(self, uid: UUID, mid: UUID, index: int) -> tuple[bytes, str]:
        row = await self.repo.participant_message(uid, mid)
        return await self._image(row if row and not row.removed else None, index)

    async def _image(self, row: Message | None, index: int) -> tuple[bytes, str]:
        if not row or not row.image_keys or not 0 <= index < len(row.image_keys):
            raise APIError(RESOURCE_NOT_FOUND, "文件不存在", 404)
        return await self.files.private_image(row.image_keys[index])

    async def threads(self, uid: UUID, page: int, size: int) -> PaginatedResponse[Thread]:
        rows, total = await self.repo.threads(uid, page, size)
        quoted = await self.repo.replies([m for _, m, _ in rows])
        items = [
            Thread(peer=brief(u), latest=letter(m, quoted.get((m.conversation_id, m.reply_to_id))), unread=n)
            for u, m, n in rows
        ]
        return PaginatedResponse(items=items, total=total, page=page, page_size=size)

    async def history(self, uid: UUID, pid: UUID, after: UUID | None, before: UUID | None) -> History:
        peer = await self.peer(uid, pid)
        thread = await self.repo.conversation(uid, pid)
        if not thread and peer.status not in ("active", "frozen"):
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        rows = await self.repo.history(thread.id, after, before) if thread else []
        quoted = await self.repo.replies(rows)
        is_following, is_followed_by = (await self.follows.relations_with(uid, [pid]))[pid]
        return History(
            waiting_reply=await self.repo.waiting_reply(thread.id, uid, pid) if thread else False,
            peer=brief(peer),
            blocked=await self.repo.blocked(uid, pid),
            is_following=is_following,
            is_followed_by=is_followed_by,
            items=[letter(m, quoted.get((m.conversation_id, m.reply_to_id))) for m in rows],
        )

    async def mark(self, uid: UUID, mid: UUID) -> None:
        await self.repo.mark(uid, mid)

    async def publish(self, admin: User, body: Announcement) -> None:
        event = SystemEvent(kind="system_notice", publisher_id=admin.id, title=body.title, content=body.content)
        await self.repo.broadcast(event, ("active", "frozen"))

    async def system_page(self, uid: UUID, page: int, size: int, unread: bool) -> PaginatedResponse[SystemNotice]:
        rows, total = await self.repo.system_page(uid, page, size, unread)
        pending_teams = {
            e.team_id for e, _ in rows
            if e.kind == "team_join_requested" and e.team_id is not None
        }
        managed = await self.roles.managed_team_ids(uid, pending_teams)
        items = [
            SystemNotice(
                id=e.id,
                kind=e.kind,
                title=e.title,
                content=e.content,
                team_id=e.team_id if e.kind != "team_join_requested" or (
                    e.team_id in managed
                ) else None,
                report_type=e.report_type,
                created_at=e.created_at,
                read_at=read_at,
            )
            for e, read_at in rows
        ]
        return PaginatedResponse(items=items, total=total, page=page, page_size=size)

    async def read_system(self, uid: UUID, nid: UUID | None) -> None:
        await self.repo.read_system(uid, nid)
