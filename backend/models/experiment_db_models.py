"""实验状态数据库模型。"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlmodel import Field, SQLModel


class ExperimentRecord(SQLModel, table=True):
    """实验状态表：每个实验（默认 default）一行 JSON 状态。"""

    __tablename__ = 'experiment_record'

    id: str = Field(default='default', primary_key=True)
    data: str = Field(default='{}', description='JSON 序列化的实验状态')
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
