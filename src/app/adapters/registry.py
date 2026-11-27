"""适配器注册表。新增平台只需在这里挂一个实例。"""
from ..core.errors import BizError
from .base import BaseAdapter
from .channels import ChannelsAdapter
from .douyin import DouyinAdapter
from .xhs import XHSAdapter

_ADAPTERS: dict[str, BaseAdapter] = {
    a.platform: a for a in (DouyinAdapter(), XHSAdapter(), ChannelsAdapter())
}


def get_adapter(platform: str) -> BaseAdapter:
    adapter = _ADAPTERS.get(platform)
    if adapter is None:
        raise BizError(1002)
    if not adapter.enabled:
        raise BizError(1002, f"{adapter.display_name}暂未启用")
    return adapter


def list_platforms() -> list[dict]:
    return [
        {"platform": a.platform, "name": a.display_name, "enabled": a.enabled}
        for a in _ADAPTERS.values()
    ]
