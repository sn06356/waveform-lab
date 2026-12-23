"""pytest 配置与公共 fixtures（面向课程实验平台后端）.

目标：
- 不依赖平台真实运行态（不启动 uvapi 服务）
- 使用内存 SQLite 覆盖进度持久化场景
"""

from __future__ import annotations

import pytest
from sqlmodel import Session, SQLModel, create_engine


@pytest.fixture(scope='session')
def engine():
    """提供内存 SQLite 引擎，并创建所有 SQLModel 表。"""
    # 导入模型，确保注册到 SQLModel.metadata
    from backend.models import experiment_db_models  # noqa: F401

    eng = create_engine('sqlite://', echo=False)
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture()
def session(engine):
    """提供每个用例独立的数据库会话（用完清空表）。"""
    with Session(engine) as s:
        yield s
        # 清理所有表数据，避免用例间污染
        for table in reversed(SQLModel.metadata.sorted_tables):
            s.execute(table.delete())
        s.commit()
