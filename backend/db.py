"""数据库初始化与确保工具.

uvapi 的 `UV_APP.create_db()` 在首次调用时会创建引擎并执行一次 `SQLModel.metadata.create_all()`。
为了保证后续新增表（如课程进度表）也能被创建，这里提供一个幂等的 ensure_db()：
- 引擎未创建：创建并建表
- 引擎已创建：再次执行 create_all 以补齐新表
"""

from __future__ import annotations

from sqlmodel import SQLModel
from uvapi import UV_APP


def ensure_db() -> None:
    """确保数据库引擎与所有已注册 SQLModel 表存在。"""
    # 导入模型，确保它们注册到 SQLModel.metadata
    from .models import experiment_db_models  # noqa: F401

    UV_APP.create_db()
    if UV_APP.db_engine:
        SQLModel.metadata.create_all(UV_APP.db_engine)
