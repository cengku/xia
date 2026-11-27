"""适配器基类。新增平台只需实现 parse()，核心链路无需改动。"""
from abc import ABC, abstractmethod

from ..core.linker import LinkInfo
from ..models.schema import ParseResult


class BaseAdapter(ABC):
    platform: str = ""
    display_name: str = ""
    # 下载上游文件时必须携带的 Referer（防盗链校验用）
    referer: str = ""
    enabled: bool = True

    @abstractmethod
    async def parse(self, link: LinkInfo) -> ParseResult:
        """把归一化后的链接变成统一资源模型。"""
        raise NotImplementedError
