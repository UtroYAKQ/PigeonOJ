"""teams 路由：按子域拆分，共享父包 router，URL 与注册顺序保持不变。"""
from importlib import import_module

from fastapi import APIRouter

router = APIRouter(prefix="/teams", tags=["teams"])

_SUBMODULES = (
    "base",
    "members",
    "invites",
    "applications",
    "problems",
    "problem_sets",
    "homework",
    "contests",
)

for _name in _SUBMODULES:
    import_module(f"app.api.v1.teams.{_name}")
