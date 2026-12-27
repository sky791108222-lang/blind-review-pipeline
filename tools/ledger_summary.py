#!/usr/bin/env python3
"""汇总盲审流水线账本（JSON Lines）。

零第三方依赖。账本字段、必填规则与 null 语义见 `docs/ledger-schema.md`。
输出：总单数、总耗时、已知成本合计（null 单独计数、不混入合计）、token 合计、
平均返工轮次、盲审命中率（有命中的单数 / 总单数），以及按施工模型
（`builder_provider` + `builder_model`）分组统计。

退出码：
- 0：汇总成功；
- 1：存在坏行或字段校验失败（stderr 逐条输出可读错误，不输出汇总）；
- 2：账本文件不存在、无法读取或不是合法 UTF-8。
"""

import argparse
import datetime
import json
import math
import re
import sys
from pathlib import Path

REQUIRED_STRING_FIELDS = (
    "id",
    "date",
    "task",
    "builder_provider",
    "builder_model",
    "reviewer_provider",
    "reviewer_model",
)
VERDICTS = ("pass", "rework", "fail")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_number(value):
    """JSON 数字：排除布尔值，且必须是有限值。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, int):
        return True
    return math.isfinite(value)


def _check_required_string(row, field, errors):
    if field not in row or row[field] is None:
        errors.append(f"缺少必填字段：{field}")
        return
    value = row[field]
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{field} 必须是非空字符串")


def _check_number(row, field, errors, *, required, integer=False, nullable=False):
    if field not in row:
        if required:
            errors.append(f"缺少必填字段：{field}")
        else:
            errors.append(f"缺少字段：{field}（可写 null，但必须显式给出）")
        return
    value = row[field]
    if value is None:
        if nullable:
            return
        errors.append(f"{field} 不能为 null")
        return
    if not _is_number(value):
        errors.append(f"{field} 必须是数字，实际为：{value!r}")
        return
    if integer and not isinstance(value, int):
        errors.append(f"{field} 必须是整数，实际为：{value!r}")
        return
    if value < 0:
        errors.append(f"{field} 不能为负数：{value!r}")


def validate_row(row):
    """校验单行账本，返回可读错误消息列表；空列表表示通过。"""
    if not isinstance(row, dict):
        return ["每行必须是 JSON 对象（不能是数组、字符串或数字等）"]

    errors = []
    for field in REQUIRED_STRING_FIELDS:
        _check_required_string(row, field, errors)

    date_value = row.get("date")
    if isinstance(date_value, str) and date_value.strip():
        message = None
        if not DATE_RE.match(date_value):
            message = f"date 必须是 YYYY-MM-DD 格式的有效日期，实际为：{date_value!r}"
        else:
            try:
                datetime.datetime.strptime(date_value, "%Y-%m-%d")
            except ValueError:
                message = f"date 不是有效日期：{date_value!r}"
        if message:
            errors.append(message)

    _check_number(
        row, "duration_minutes", errors, required=True, nullable=False
    )
    _check_number(
        row, "input_tokens", errors, required=False, integer=True, nullable=True
    )
    _check_number(
        row, "output_tokens", errors, required=False, integer=True, nullable=True
    )
    _check_number(row, "cost_usd", errors, required=False, nullable=True)
    _check_number(
        row, "rework_rounds", errors, required=True, integer=True, nullable=False
    )
    _check_number(
        row, "review_hits", errors, required=True, integer=True, nullable=False
    )

    if "verdict" not in row or row["verdict"] is None:
        errors.append("缺少必填字段：verdict")
    else:
        verdict = row["verdict"]
        if not isinstance(verdict, str) or verdict not in VERDICTS:
            errors.append(
                f"verdict 非法：{verdict!r}；允许值：{' / '.join(VERDICTS)}"
            )

    return errors


def parse_ledger(text):
    """解析 jsonl 文本，返回 (有效行列表, 错误消息列表)。"""
    rows = []
    errors = []
    seen_ids = {}
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(
                f"第 {lineno} 行：不是合法 JSON：{exc.msg}（第 {exc.colno} 列）"
            )
            continue
        row_errors = validate_row(row)
        if row_errors:
            for message in row_errors:
                errors.append(f"第 {lineno} 行：{message}")
            continue
        row_id = row["id"]
        if row_id in seen_ids:
            errors.append(
                f"第 {lineno} 行：id 重复：{row_id!r}"
                f"（首次出现在第 {seen_ids[row_id]} 行）"
            )
            continue
        seen_ids[row_id] = lineno
        rows.append(row)
    return rows, errors


def _empty_stats():
    return {
        "orders": 0,
        "duration": 0,
        "known_cost": 0.0,
        "known_cost_count": 0,
        "null_cost_count": 0,
        "rework_total": 0,
        "hit_orders": 0,
        "hits_total": 0,
    }


def _accumulate(stats, row):
    stats["orders"] += 1
    stats["duration"] += row["duration_minutes"]
    if row["cost_usd"] is None:
        stats["null_cost_count"] += 1
    else:
        stats["known_cost"] += row["cost_usd"]
        stats["known_cost_count"] += 1
    stats["rework_total"] += row["rework_rounds"]
    stats["hits_total"] += row["review_hits"]
    if row["review_hits"] > 0:
        stats["hit_orders"] += 1


def _format_duration(value):
    rounded = round(float(value), 2)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def _format_cost(stats):
    if stats["known_cost_count"] == 0:
        return (
            f"无已知值（计入 0 单；null {stats['null_cost_count']} 单未计入）"
        )
    return (
        f"{stats['known_cost']:.2f} USD（计入 {stats['known_cost_count']} 单；"
        f"null {stats['null_cost_count']} 单未计入）"
    )


def _format_tokens(total, known_count, null_count):
    if known_count == 0:
        return f"无已知值（已知 0 单；null {null_count} 单）"
    return f"{total}（已知 {known_count} 单；null {null_count} 单）"


def summarize(rows):
    """返回总体统计与按施工模型分组的统计。"""
    overall = _empty_stats()
    groups = {}
    for row in rows:
        _accumulate(overall, row)
        key = (row["builder_provider"], row["builder_model"])
        group_stats = groups.get(key)
        if group_stats is None:
            group_stats = _empty_stats()
            groups[key] = group_stats
        _accumulate(group_stats, row)

    input_known = [row["input_tokens"] for row in rows if row["input_tokens"] is not None]
    output_known = [
        row["output_tokens"] for row in rows if row["output_tokens"] is not None
    ]
    overall["input_tokens_total"] = sum(input_known)
    overall["input_tokens_known"] = len(input_known)
    overall["input_tokens_null"] = len(rows) - len(input_known)
    overall["output_tokens_total"] = sum(output_known)
    overall["output_tokens_known"] = len(output_known)
    overall["output_tokens_null"] = len(rows) - len(output_known)
    return overall, groups


def format_summary(rows, source_label):
    overall, groups = summarize(rows)
    lines = [f"账本汇总：{source_label}"]

    orders = overall["orders"]
    avg_rework = overall["rework_total"] / orders if orders else 0.0
    hit_rate = overall["hit_orders"] / orders * 100 if orders else 0.0
    lines.extend(
        [
            f"- 总单数：{orders} 单",
            f"- 总耗时：{_format_duration(overall['duration'])} 分钟",
            f"- 已知成本合计：{_format_cost(overall)}",
            "- 输入 token："
            + _format_tokens(
                overall["input_tokens_total"],
                overall["input_tokens_known"],
                overall["input_tokens_null"],
            ),
            "- 输出 token："
            + _format_tokens(
                overall["output_tokens_total"],
                overall["output_tokens_known"],
                overall["output_tokens_null"],
            ),
            f"- 平均返工轮次：{avg_rework:.2f} 轮"
            f"（返工合计 {overall['rework_total']} 轮 / {orders} 单）",
            f"- 盲审命中率：{hit_rate:.1f}%"
            f"（有命中 {overall['hit_orders']} 单 / 总单数 {orders} 单；"
            f"真命中合计 {overall['hits_total']} 条）",
            "",
            "按施工模型分组：",
        ]
    )
    for (provider, model), group in groups.items():
        group_avg = group["rework_total"] / group["orders"]
        group_rate = group["hit_orders"] / group["orders"] * 100
        lines.append(
            f"- {provider} / {model}：{group['orders']} 单；"
            f"耗时 {_format_duration(group['duration'])} 分钟；"
            f"已知成本：{_format_cost(group)}；"
            f"平均返工 {group_avg:.2f} 轮；"
            f"盲审命中率 {group_rate:.1f}%"
            f"（{group['hit_orders']}/{group['orders']} 单）；"
            f"真命中 {group['hits_total']} 条"
        )
    if not groups:
        lines.append("- （无记录）")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="汇总账本 jsonl：单数、耗时、成本、返工、盲审命中率与施工模型分组。"
    )
    parser.add_argument(
        "ledger",
        help="账本 jsonl 文件路径，例如 examples/ledger.example.jsonl",
    )
    args = parser.parse_args(argv)
    path = Path(args.ledger)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"错误：找不到账本文件：{args.ledger}", file=sys.stderr)
        return 2
    except UnicodeDecodeError as exc:
        print(
            f"错误：账本文件不是合法 UTF-8 文本：{args.ledger}（{exc}）",
            file=sys.stderr,
        )
        return 2
    except OSError as exc:
        print(f"错误：无法读取账本文件 {args.ledger}：{exc}", file=sys.stderr)
        return 2

    rows, errors = parse_ledger(text)
    if errors:
        for message in errors:
            print(f"错误：{message}", file=sys.stderr)
        print(f"账本校验失败：共 {len(errors)} 项错误。", file=sys.stderr)
        return 1
    print(format_summary(rows, args.ledger))
    return 0


if __name__ == "__main__":
    sys.exit(main())
