"""对象存储抽象层（本地磁盘 TTL 存储与纯 httpx OSS 签名客户端）。"""
from app.platform.storage.object_store import (
    DEFAULT_PODCAST_TTL_DAYS,
    LocalDiskObjectStore,
    ObjectStore,
    OssObjectStore,
    StoredObjectMeta,
    get_object_store,
    normalize_object_key,
    podcast_audio_object_key,
    set_object_store_for_test,
    sign_oss_headers,
)

__all__ = [
    "DEFAULT_PODCAST_TTL_DAYS",
    "LocalDiskObjectStore",
    "ObjectStore",
    "OssObjectStore",
    "StoredObjectMeta",
    "get_object_store",
    "normalize_object_key",
    "podcast_audio_object_key",
    "set_object_store_for_test",
    "sign_oss_headers",
]
