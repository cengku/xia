"""业务错误码。与方案 §6.4 保持一致。"""

ERROR_MESSAGES: dict[int, str] = {
    0: "ok",
    1001: "链接无法识别，请粘贴完整的分享链接",
    1002: "暂不支持该平台",
    1003: "内容不存在或已删除",
    1004: "该内容需要登录态，暂不支持",
    1005: "触发平台风控，请稍后重试",
    1006: "解析签名已失效，请联系维护者更新",
    2001: "下载链接已过期，请重新解析",
    5000: "服务器内部错误",
}


class BizError(Exception):
    """可预期的业务异常，会被全局处理器转成统一响应体。"""

    def __init__(self, code: int, detail: str | None = None):
        self.code = code
        self.msg = detail or ERROR_MESSAGES.get(code, "未知错误")
        super().__init__(self.msg)

    def __str__(self) -> str:
        return f"[{self.code}] {self.msg}"
