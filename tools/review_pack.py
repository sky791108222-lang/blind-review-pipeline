#!/usr/bin/env python3
"""打包盲审包：工单全文 + diff + 测试结果，明确不含施工者自述。

零第三方依赖。输入工单文件、diff（`--diff` 文件或 `--base` 指定 git ref）与
测试结果文件，输出一份 Markdown 盲审包：

1. 工单全文；
2. diff（`--diff` 读取已有 diff 文件；否则在仓库内执行 `git diff <base>`，
   未给 `--base` 时默认 `HEAD`，并附带未跟踪的新文件，忽略 `.gitignore` 中的文件）；
3. 测试结果原文；
4. 验收清单（默认自动从工单「验收标准」节抽取清单项；`--lite` 跳过，
   工单无该节时省略并注明）；
5. 包末尾固定输出格式节（必须改 / 建议两档，每条带文件:行号与理由）。

盲审包不读取、不包含施工者自述。`--out` 写文件（自动创建父目录），
不传则输出到 stdout。

退出码：
- 0：成功；
- 2：输入文件缺失/不可读、git 执行失败或输出写入失败（含参数错误）。
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

TITLE_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
LIST_ITEM_RE = re.compile(r"^\s{0,3}[-*+]\s+(?:\[[ xX]\]\s*)?(.+?)\s*$")


class PackError(Exception):
    """盲审包生成过程中的可读错误。"""


def _read_text(path_str, kind):
    path = Path(path_str)
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PackError(f"找不到{kind}：{path_str}")
    except UnicodeDecodeError as exc:
        raise PackError(f"{kind}不是合法的 UTF-8 文本：{path_str}（{exc}）")
    except OSError as exc:
        raise PackError(f"无法读取{kind} {path_str}：{exc}")


def _run_git(repo, args, ok_codes=(0,)):
    cmd = ["git", "-C", str(repo)] + list(args)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        raise PackError(
            "找不到 git 命令，无法自动生成 diff；请改用 --diff 传入 diff 文件"
        )
    except OSError as exc:
        raise PackError(f"无法执行 git：{exc}")
    if result.returncode not in ok_codes:
        detail = (result.stderr or result.stdout or "").strip()
        if not detail:
            detail = f"git 退出码 {result.returncode}"
        raise PackError(
            f"git 执行失败（{' '.join(cmd)}）：{detail}；"
            "请确认 --repo 指向 git 仓库、--base 为有效 ref，"
            "或改用 --diff 传入 diff 文件"
        )
    return result.stdout


def _git_diff(repo, base):
    """返回 (diff 文本, 来源说明)。含未跟踪但未被忽略的新文件。"""
    parts = []
    diff_text = _run_git(repo, ["diff", base])
    if diff_text.strip():
        parts.append(diff_text.rstrip("\n"))

    untracked_raw = _run_git(
        repo, ["ls-files", "--others", "--exclude-standard", "-z"]
    )
    untracked_files = [item for item in untracked_raw.split("\0") if item]
    untracked_count = 0
    for rel_path in untracked_files:
        new_diff = _run_git(
            repo,
            ["diff", "--no-index", "--", os.devnull, rel_path],
            ok_codes=(0, 1),
        )
        if new_diff.strip():
            parts.append(new_diff.rstrip("\n"))
            untracked_count += 1

    combined = "\n".join(parts)
    if combined:
        combined += "\n"
    label = f"`git diff {base}`（仓库 `{repo}`"
    if untracked_count:
        label += f"；含 {untracked_count} 个未跟踪文件"
    label += "）"
    return combined, label


def _extract_title(ticket_text):
    match = TITLE_RE.search(ticket_text)
    if not match:
        return None
    return match.group(1).strip()


def _extract_acceptance_items(ticket_text):
    """从工单「验收标准」一节抽取清单项文本；没有该节或无清单项时返回空列表。"""
    lines = ticket_text.splitlines()
    in_section = False
    items = []
    for line in lines:
        heading = re.match(r"^(#{1,2})\s+(.+?)\s*$", line)
        if heading:
            if in_section:
                break
            title = heading.group(2).strip()
            if title.startswith("验收标准"):
                in_section = True
            continue
        if not in_section:
            continue
        match = LIST_ITEM_RE.match(line)
        if match:
            items.append(match.group(1).strip())
    return items


def _fence_for(text):
    longest = 0
    current = 0
    for ch in text:
        if ch == "`":
            current += 1
            if current > longest:
                longest = current
        else:
            current = 0
    return "`" * max(3, longest + 1)


def _fenced(text, lang="", empty_placeholder="（无内容）"):
    content = text.strip("\n")
    if not content.strip():
        content = empty_placeholder
    fence = _fence_for(content)
    return f"{fence}{lang}\n{content}\n{fence}"


def build_review_pack(
    ticket_text,
    diff_text,
    test_text,
    *,
    ticket_label,
    diff_label,
    test_label,
    lite=False,
):
    """组装盲审包 Markdown；不含施工者自述，默认附验收清单与输出格式。"""
    title = _extract_title(ticket_text)
    acceptance_items = [] if lite else _extract_acceptance_items(ticket_text)
    lines = [f"# 盲审包：{title}" if title else "# 盲审包", ""]
    lines.extend(
        [
            "> 本盲审包仅包含工单全文、diff、测试结果与验收清单/输出格式，明确不含施工者自述；",
            "> 盲审席只看本包内容，施工者自述不作为审查依据。",
            "",
            f"- 工单来源：`{ticket_label}`",
            f"- diff 来源：{diff_label}",
            f"- 测试结果来源：`{test_label}`",
            "",
            "## 一、工单全文",
            "",
            ticket_text.strip(),
            "",
            "## 二、Diff",
            "",
            _fenced(diff_text, "diff", "（无 diff 变更）"),
            "",
            "## 三、测试结果",
            "",
            _fenced(test_text, "text", "（无测试输出）"),
            "",
        ]
    )
    if not lite:
        if acceptance_items:
            lines.extend(
                [
                    "## 验收清单",
                    "",
                    "> 请逐条判定过/不过，并写明依据（文件:行号或测试输出）。",
                    "",
                ]
            )
            for item in acceptance_items:
                lines.append(f"- [ ] {item}")
            lines.append("")
        else:
            lines.extend(
                [
                    "> 说明：工单未包含「验收标准」清单项，验收清单省略（无清单）。",
                    "",
                ]
            )
    lines.extend(
        [
            "## 输出格式",
            "",
            "盲审意见必须分「必须改」与「建议」两档；每条意见都必须写明 `文件:行号` 与理由。",
            "",
            "- 必须改：必须返工并复审；每条写明 `文件:行号` 与理由。",
            "- 建议：可不改，但需说明取舍；每条写明 `文件:行号` 与理由。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="打包盲审包：工单全文、diff、测试结果、验收清单与输出格式（不含施工者自述）。"
    )
    parser.add_argument("--ticket", required=True, help="工单文件路径")
    diff_group = parser.add_mutually_exclusive_group()
    diff_group.add_argument(
        "--diff",
        help="已有的 unified diff 文件路径（与 --base 二选一）",
    )
    diff_group.add_argument(
        "--base",
        help="git base ref，例如 HEAD 或 main；未给 --diff/--base 时默认 HEAD",
    )
    parser.add_argument(
        "--tests",
        "--test-results",
        dest="tests",
        required=True,
        help="测试结果文本文件路径",
    )
    parser.add_argument(
        "--out",
        help="盲审包输出文件路径（自动创建父目录）；不传则输出到 stdout",
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="执行 git diff 的仓库目录（默认当前目录）",
    )
    parser.add_argument(
        "--lite",
        action="store_true",
        help="跳过验收清单节（强审查者用），保留输出格式节",
    )
    args = parser.parse_args(argv)

    try:
        ticket_text = _read_text(args.ticket, "工单文件")
        test_text = _read_text(args.tests, "测试结果文件")
        if args.diff is not None:
            diff_text = _read_text(args.diff, "diff 文件")
            diff_label = f"文件 `{args.diff}`"
        else:
            base = args.base if args.base is not None else "HEAD"
            diff_text, diff_label = _git_diff(args.repo, base)
        pack = build_review_pack(
            ticket_text,
            diff_text,
            test_text,
            ticket_label=args.ticket,
            diff_label=diff_label,
            test_label=args.tests,
            lite=args.lite,
        )
    except PackError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    if args.out:
        out_path = Path(args.out)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(pack, encoding="utf-8")
        except OSError as exc:
            print(f"错误：无法写入盲审包 {args.out}：{exc}", file=sys.stderr)
            return 2
        print(f"盲审包已写入：{args.out}")
    else:
        sys.stdout.write(pack)
    return 0


if __name__ == "__main__":
    sys.exit(main())
