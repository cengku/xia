"""视频号适配器（占位）。

视频流地址只在微信客户端内通过 WeixinJSBridge 传递，文件本身还有私有加密，
服务端拿不到，必须依赖本机 MITM 代理客户端。见技术方案 §11.2。

预留此文件的作用：路由、错误码、数据结构都已定型，
后续接入时只需在 parse() 里改成本机 Agent 的 HTTP 调用，核心链路不动。
"""
from ..core.errors import BizError
from ..core.linker import LinkInfo
from ..models.schema import ParseResult
from .base import BaseAdapter


class ChannelsAdapter(BaseAdapter):
    platform = "channels"
    display_name = "视频号"
    referer = "https://channels.weixin.qq.com/"
    enabled = False

    async def parse(self, link: LinkInfo) -> ParseResult:
        raise BizError(
            1002,
            "视频号暂未启用：需要本机代理客户端抓取并解密，无法在服务端完成",
        )
