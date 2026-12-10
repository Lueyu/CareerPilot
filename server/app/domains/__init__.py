"""求职学习业务领域层：assessment、bank、config_control、devices、ingest、learning、podcast、project、public、study。

依赖边界：允许向下依赖 `app.ai`、`app.platform`、`app.models`、`app.config`、`app.db`；严禁反向导入 `app.api` 或 `app.entrypoints`。
"""

__all__ = ["assessment", "bank", "config_control", "devices", "ingest", "learning", "podcast", "project", "public", "study"]
