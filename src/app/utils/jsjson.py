"""从 HTML 里抠出内嵌的 JS 对象（_ROUTER_DATA / __INITIAL_STATE__）。

不能用正则，因为 JSON 里有嵌套花括号；这里做括号配对扫描，并正确处理字符串内的括号。
"""
import json

REPLACEMENTS = (("undefined", "null"), ("NaN", "null"), ("Infinity", "null"))


def extract_js_object(text: str, marker: str, fix_js_literals: bool = True) -> dict | None:
    idx = text.find(marker)
    if idx < 0:
        return None
    start = text.find("{", idx)
    if start < 0:
        return None

    depth = 0
    in_str = False
    quote = ""
    escaped = False

    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                in_str = False
            continue
        if ch in "\"'":
            in_str, quote = True, ch
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return _loads(text[start : i + 1], fix_js_literals)
    return None


def _loads(raw: str, fix: bool) -> dict | None:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    if not fix:
        return None
    fixed = raw
    for src, dst in REPLACEMENTS:
        fixed = fixed.replace(src, dst)
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        return None


def walk(node):
    """深度优先遍历，产出所有 dict 节点。"""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def find_first(node, predicate):
    for candidate in walk(node):
        try:
            if predicate(candidate):
                return candidate
        except Exception:  # noqa: BLE001
            continue
    return None
