"""兼容层：V1 的 storage.connection 现在直接委托给 app.db。

老代码 from app.storage import connection 继续可用，但表结构、迁移和 WAL
都在 app.db 里统一维护，不再有两套建表语句。
"""
from __future__ import annotations

from app.db import connection  # noqa: F401
