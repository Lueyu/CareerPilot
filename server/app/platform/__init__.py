"""通用平台与安全底座：认证与密钥（auth）、云端语音识别/合成（asr/tts）、错误分类目录（errors）、工作空间（workspace）、仓库客户端（repos）、文档隔离解析（documents）、安全出站（security）、运行时原语（runtime）与多语言（i18n）。

依赖边界：仅允许依赖 `app.models`、`app.config`、`app.db`；严禁导入 `app.ai`、`app.domains`、`app.api` 或 `app.entrypoints`。
"""

__all__ = ["asr", "auth", "documents", "errors", "i18n", "repos", "runtime", "security", "storage", "tts", "workspace"]
