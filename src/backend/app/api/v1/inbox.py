from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile

from app.api.deps import InboxServiceDep, get_current_admin, get_current_user
from app.models.user import User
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
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok

router = APIRouter(prefix="/inbox", tags=["inbox"])


@router.get("/unread-count", response_model=ApiResponse[Counts])
async def counts(service: InboxServiceDep, user: User = Depends(get_current_user)) -> ApiResponse[Counts]:
    return ok(await service.counts(user.id))


@router.get("/notifications", response_model=ApiResponse[PaginatedResponse[Notice]])
async def notices(
    service: InboxServiceDep,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    unread: bool = False,
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[Notice]]:
    return ok(await service.notices(user, page, page_size, unread))


@router.post("/notifications/read", response_model=ApiResponse[None])
async def read(
    service: InboxServiceDep, nid: UUID | None = None, user: User = Depends(get_current_user)
) -> ApiResponse[None]:
    return ok(await service.read(user.id, nid))


@router.get("/comments/{cid}", response_model=ApiResponse[Location])
async def locate(service: InboxServiceDep, cid: UUID, user: User = Depends(get_current_user)) -> ApiResponse[Location]:
    return ok(await service.locate(user, cid))


@router.get("/settings", response_model=ApiResponse[Preferences])
async def preferences(service: InboxServiceDep, user: User = Depends(get_current_user)) -> ApiResponse[Preferences]:
    return ok(await service.preferences(user.id))


@router.put("/settings", response_model=ApiResponse[None])
async def update(
    service: InboxServiceDep, body: Preferences, user: User = Depends(get_current_user)
) -> ApiResponse[None]:
    return ok(await service.update(user.id, body))


@router.get("/blocks", response_model=ApiResponse[list[AuthorBrief]])
async def blocks(service: InboxServiceDep, user: User = Depends(get_current_user)) -> ApiResponse[list[AuthorBrief]]:
    return ok(await service.blocks(user.id))


@router.put("/blocks/{pid}", response_model=ApiResponse[None])
async def block(service: InboxServiceDep, pid: UUID, user: User = Depends(get_current_user)) -> ApiResponse[None]:
    return ok(await service.block(user.id, pid, True))


@router.delete("/blocks/{pid}", response_model=ApiResponse[None])
async def unblock(service: InboxServiceDep, pid: UUID, user: User = Depends(get_current_user)) -> ApiResponse[None]:
    return ok(await service.block(user.id, pid, False))


@router.get("/conversations", response_model=ApiResponse[PaginatedResponse[Thread]])
async def threads(
    service: InboxServiceDep,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[Thread]]:
    return ok(await service.threads(user.id, page, page_size))


@router.get("/conversations/{pid}", response_model=ApiResponse[History])
async def history(
    service: InboxServiceDep,
    pid: UUID,
    after: UUID | None = None,
    before: UUID | None = None,
    user: User = Depends(get_current_user),
) -> ApiResponse[History]:
    return ok(await service.history(user.id, pid, after, before))


@router.post("/messages/{mid}/read", response_model=ApiResponse[None])
async def mark(service: InboxServiceDep, mid: UUID, user: User = Depends(get_current_user)) -> ApiResponse[None]:
    return ok(await service.mark(user.id, mid))


@router.get("/system", response_model=ApiResponse[PaginatedResponse[SystemNotice]])
async def system_page(
    service: InboxServiceDep,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    unread: bool = False,
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[SystemNotice]]:
    return ok(await service.system_page(user.id, page, page_size, unread))


@router.post("/system/read", response_model=ApiResponse[None])
async def read_system(
    service: InboxServiceDep, nid: UUID | None = None, user: User = Depends(get_current_user)
) -> ApiResponse[None]:
    return ok(await service.read_system(user.id, nid))


@router.post("/system", response_model=ApiResponse[None])
async def publish(
    body: Announcement, service: InboxServiceDep, admin: User = Depends(get_current_admin)
) -> ApiResponse[None]:
    return ok(await service.publish(admin, body))


@router.post("/conversations/{pid}", response_model=ApiResponse[Letter])
async def send(
    service: InboxServiceDep,
    pid: UUID,
    content: str = Form(..., min_length=1, max_length=2000, pattern=r"\S"),
    images: list[UploadFile] = File(default=[], max_length=4),
    user: User = Depends(get_current_user),
) -> ApiResponse[Letter]:
    return ok(await service.send(user.id, pid, Send(content=content), images))


def _private_response(image: tuple[bytes, str]) -> Response:
    content, mime = image
    return Response(
        content,
        media_type=mime,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.get("/messages/{mid}/images/{index}")
async def read_image(
    service: InboxServiceDep, mid: UUID, index: int, user: User = Depends(get_current_user)
) -> Response:
    return _private_response(await service.image(user.id, mid, index))


@router.get("/reports/{report_id}/images/{index}")
async def reported_image(
    service: InboxServiceDep, report_id: UUID, index: int, admin: User = Depends(get_current_admin)
) -> Response:
    return _private_response(await service.reported_image(report_id, index))
