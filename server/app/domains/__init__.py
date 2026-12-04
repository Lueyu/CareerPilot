"""求职学习七大业务领域层：study、assessment、bank、learning、project、podcast、public。

依赖边界：允许向下依赖 `app.ai`、`app.platform`、`app.models`、`app.config`、`app.db`；严禁反向导入 `app.api` 或 `app.entrypoints`。
"""

__all__ = ["assessment", "bank", "learning", "podcast", "project", "public", "study"]
