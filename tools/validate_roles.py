#!/usr/bin/env python3
"""校验 roles.yaml：五席完整性、字段合法性、施工/审查 provider 分离。

零第三方依赖：`roles.yaml` 由本文件内置的简易解析器读取，只支持本项目示例
使用的 YAML 子集（映射、注释、标量、布尔、数字），遇到坏配置会给出带行号的
可读报错。解析规则：

- 使用空格缩进（禁止 Tab），子级比父级多缩进；
- 支持 `key: value` 映射，值为空表示开启下一级映射；
- 支持 `#` 注释（引号内的 `#` 不视为注释）；
- 支持单/双引号字符串、整数、小数、`true`/`false`、`null`。
"""

import argparse
import re
import sys
from pathlib import Path

REQUIRED_SEATS = ("owner", "coordinator", "designer", "builder", "reviewer")
REQUIRED_FIELDS = (
    "provider",
    "model",
    "entry",
    "command",
    "budget_usd_per_task",
)
ENTRY_TYPES = ("orca", "headless-cli", "api", "manual")
SEPARATION_PAIRS = (
    ("designer", "reviewer"),
    ("builder", "reviewer"),
)

KEY_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
INT_RE = re.compile(r"^-?\d+$")
FLOAT_RE = re.compile(r"^-?(?:\d+\.\d*|\d*\.\d+)$")


class ConfigError(Exception):
    """配置解析错误，带行号。"""

    def __init__(self, message, lineno=None):
        self.message = message
        self.lineno = lineno
        if lineno is None:
            super().__init__(message)
        else:
            super().__init__(f"第 {lineno} 行：{message}")


def _strip_comment(line):
    """去掉引号外的行尾注释，保留行首缩进。"""
    quote = None
    escaped = False
    out = []
    for ch in line:
        if quote is not None:
            out.append(ch)
            if quote == '"' and escaped:
                escaped = False
            elif quote == '"' and ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
            out.append(ch)
        elif ch == "#" and (not out or out[-1] in (" ", "\t")):
            break
        else:
            out.append(ch)
    return "".join(out).rstrip()


def _split_key_value(text, lineno):
    """在引号外的第一个冒号处切分键和值。"""
    quote = None
    escaped = False
    for idx, ch in enumerate(text):
        if quote is not None:
            if quote == '"' and escaped:
                escaped = False
            elif quote == '"' and ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
        elif ch == ":":
            return text[:idx], text[idx + 1 :]
    raise ConfigError("缺少冒号，无法解析为“键: 值”", lineno)


def _unescape_double(text, lineno):
    mapping = {
        "\\": "\\",
        '"': '"',
        "n": "\n",
        "t": "\t",
        "r": "\r",
    }
    out = []
    idx = 0
    while idx < len(text):
        ch = text[idx]
        if ch != "\\":
            out.append(ch)
            idx += 1
            continue
        idx += 1
        if idx >= len(text):
            raise ConfigError("双引号字符串以未完成的转义结尾", lineno)
        escaped = text[idx]
        if escaped not in mapping:
            raise ConfigError(f"不支持的转义序列 \\{escaped}", lineno)
        out.append(mapping[escaped])
        idx += 1
    return "".join(out)


def _parse_scalar(raw, lineno):
    if not raw:
        raise ConfigError("值不能为空", lineno)
    if raw[0] in ('"', "'"):
        quote = raw[0]
        if len(raw) < 2 or raw[-1] != quote:
            raise ConfigError("引号未闭合", lineno)
        inner = raw[1:-1]
        if quote == '"':
            return _unescape_double(inner, lineno)
        return inner.replace("''", "'")
    if raw in ("true", "True", "TRUE"):
        return True
    if raw in ("false", "False", "FALSE"):
        return False
    if raw in ("null", "Null", "NULL", "~"):
        return None
    if INT_RE.match(raw):
        return int(raw)
    if FLOAT_RE.match(raw):
        return float(raw)
    return raw


class _Frame:
    __slots__ = ("indent", "mapping", "child_indent")

    def __init__(self, indent, mapping):
        self.indent = indent
        self.mapping = mapping
        self.child_indent = None


def parse_simple_yaml(text):
    """解析 roles.yaml 所需的 YAML 子集，失败时抛出带行号的 ConfigError。"""
    root = {}
    stack = [_Frame(-1, root)]
    for lineno, raw in enumerate(text.splitlines(), 1):
        leading = raw[: len(raw) - len(raw.lstrip(" \t"))]
        if "\t" in leading:
            raise ConfigError("缩进不能使用 Tab，请改用空格", lineno)
        line = _strip_comment(raw)
        content = line.strip()
        if not content:
            continue
        if content == "-" or content.startswith("- "):
            raise ConfigError("当前解析器不支持列表项，请改用映射", lineno)
        indent = len(line) - len(line.lstrip(" "))
        key_part, value_part = _split_key_value(content, lineno)
        key = key_part.strip()
        value = value_part.strip()
        if not key or not KEY_RE.match(key):
            raise ConfigError(f"键名不合法：{key!r}", lineno)
        while stack and indent <= stack[-1].indent:
            stack.pop()
        if not stack:
            raise ConfigError("缩进异常：找不到上一级配置", lineno)
        frame = stack[-1]
        if frame.child_indent is None:
            frame.child_indent = indent
        elif indent != frame.child_indent:
            raise ConfigError(
                f"缩进不一致：此处应为 {frame.child_indent} 个空格，实际为 {indent} 个",
                lineno,
            )
        if key in frame.mapping:
            raise ConfigError(f"键名重复：{key}", lineno)
        if value == "":
            child = {}
            frame.mapping[key] = child
            stack.append(_Frame(indent, child))
        else:
            frame.mapping[key] = _parse_scalar(value, lineno)
    return root


def _family_of(seats, seat_name):
    seat = seats.get(seat_name)
    if not isinstance(seat, dict):
        return None
    provider = seat.get("provider")
    if not isinstance(provider, str) or not provider.strip():
        return None
    return provider.strip().lower()


def validate_config(config):
    """返回 (errors, warnings)，均为可读中文消息列表。"""
    errors = []
    warnings = []
    if not isinstance(config, dict):
        return ["顶层配置必须是映射"], warnings

    allow_same_provider = config.get("allow_same_provider", False)
    if not isinstance(allow_same_provider, bool):
        errors.append("allow_same_provider 必须是 true 或 false")
        allow_same_provider = False

    seats = config.get("seats")
    if seats is None:
        errors.append(
            "缺少 seats 配置块（应包含五席：" + " / ".join(REQUIRED_SEATS) + "）"
        )
        return errors, warnings
    if not isinstance(seats, dict):
        errors.append(
            "seats 必须是映射（每席包含 provider/model/entry/command/budget_usd_per_task）"
        )
        return errors, warnings

    for seat in REQUIRED_SEATS:
        if seat not in seats:
            errors.append(
                f"缺少席位：{seat}（必需五席：{' / '.join(REQUIRED_SEATS)}）"
            )

    for seat_name, seat_cfg in seats.items():
        if not isinstance(seat_cfg, dict):
            errors.append(f"席位 {seat_name} 必须是映射，不能是单个值")
            continue
        for field in REQUIRED_FIELDS:
            if field not in seat_cfg or seat_cfg[field] is None:
                errors.append(f"席位 {seat_name} 缺少必填字段：{field}")
        for field in ("provider", "model", "command"):
            if field in seat_cfg and seat_cfg[field] is not None:
                value = seat_cfg[field]
                if not isinstance(value, str) or not value.strip():
                    errors.append(f"席位 {seat_name} 的 {field} 必须是非空字符串")
        if "entry" in seat_cfg and seat_cfg["entry"] is not None:
            entry = seat_cfg["entry"]
            if not isinstance(entry, str) or entry not in ENTRY_TYPES:
                errors.append(
                    f"席位 {seat_name} 的 entry 非法：{entry!r}；"
                    f"允许值：{' / '.join(ENTRY_TYPES)}"
                )
        if (
            "budget_usd_per_task" in seat_cfg
            and seat_cfg["budget_usd_per_task"] is not None
        ):
            budget = seat_cfg["budget_usd_per_task"]
            if isinstance(budget, bool) or not isinstance(budget, (int, float)):
                errors.append(
                    f"席位 {seat_name} 的 budget_usd_per_task 必须是数字（美元），"
                    f"实际为：{budget!r}"
                )
            elif budget < 0:
                errors.append(
                    f"席位 {seat_name} 的 budget_usd_per_task 不能为负数：{budget!r}"
                )

    for left, right in SEPARATION_PAIRS:
        left_family = _family_of(seats, left)
        right_family = _family_of(seats, right)
        if left_family is None or right_family is None or left_family != right_family:
            continue
        left_cfg = seats[left]
        right_cfg = seats[right]
        detail = (
            f"{left}（{left_cfg.get('provider')} / {left_cfg.get('model')}）"
            f" 与 {right}（{right_cfg.get('provider')} / {right_cfg.get('model')}）"
            f" 同属 provider 家族 '{left_family}'"
        )
        if allow_same_provider:
            warnings.append(
                f"分离校验：{detail}；已由 allow_same_provider: true 放行，"
                "盲审独立性会减弱，请确认这是有意为之。"
            )
        else:
            errors.append(
                f"分离校验失败：{detail}；同家不同档同样视为同家。"
                "请更换其中一席的 provider 家族，或在配置顶层显式设置 "
                "allow_same_provider: true（会输出警告）。"
            )
    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="校验 roles.yaml：五席完整性、字段合法性、施工/审查 provider 分离。"
    )
    parser.add_argument(
        "config",
        help="roles 配置文件路径，例如 examples/roles.yaml",
    )
    args = parser.parse_args(argv)
    path = Path(args.config)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"错误：找不到配置文件：{args.config}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"错误：无法读取配置文件 {args.config}：{exc}", file=sys.stderr)
        return 2
    try:
        config = parse_simple_yaml(text)
    except ConfigError as exc:
        print(f"配置解析失败：{exc}", file=sys.stderr)
        return 2

    errors, warnings = validate_config(config)
    for warning in warnings:
        print(f"警告：{warning}", file=sys.stderr)
    if errors:
        for error in errors:
            print(f"错误：{error}", file=sys.stderr)
        print(f"校验失败：共 {len(errors)} 项错误。", file=sys.stderr)
        return 1
    seats = config.get("seats", {})
    seat_count = len(seats) if isinstance(seats, dict) else 0
    if warnings:
        suffix = (
            f"（含 {len(warnings)} 条警告，"
            "已按 allow_same_provider: true 放行）"
        )
    else:
        suffix = ""
    print(
        f"roles 校验通过：{args.config}（{seat_count} 个席位，"
        f"分离校验通过）{suffix}。"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
