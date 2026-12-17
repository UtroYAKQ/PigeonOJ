"""admin 路由：按子域拆分，共享父包 router，URL 与注册顺序保持不变。"""
from importlib import import_module

from fastapi import APIRouter

router = APIRouter(prefix="/admin", tags=["admin"])

_SUBMODULES = (
    "users",
    "configs",
    "logs",
    "sandbox",
    "system",
    "reports",
    "community",
    "tags",
    "problems",
    "contests",
    "virtual_sessions",
    "problem_sets",
    "homeworks",
    "teams",
    "orgs",
)

for _name in _SUBMODULES:
    import_module(f"app.api.v1.admin.{_name}")
