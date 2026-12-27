import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL = REPO_ROOT / "tools" / "ledger_summary.py"
EXAMPLE = REPO_ROOT / "examples" / "ledger.example.jsonl"


def _row(**overrides):
    row = {
        "id": "order-0001",
        "date": "2026-12-01",
        "task": "示例任务",
        "builder_provider": "deepseek",
        "builder_model": "deepseek-harness",
        "reviewer_provider": "workbuddy",
        "reviewer_model": "workbuddy-code-hy4",
        "duration_minutes": 10,
        "input_tokens": 100,
        "output_tokens": 50,
        "cost_usd": 1.0,
        "rework_rounds": 0,
        "review_hits": 0,
        "verdict": "pass",
    }
    row.update(overrides)
    return row


def _jsonl(rows):
    return "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n"


class LedgerSummaryTest(unittest.TestCase):
    def run_tool_path(self, path):
        return subprocess.run(
            [sys.executable, str(TOOL), str(path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )

    def run_tool_text(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.jsonl"
            path.write_text(text, encoding="utf-8")
            return self.run_tool_path(path)

    def test_example_ledger_matches_manual_calculation(self):
        result = self.run_tool_path(EXAMPLE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        out = result.stdout
        self.assertIn("- 总单数：3 单", out)
        self.assertIn("- 总耗时：135 分钟", out)
        self.assertIn(
            "- 已知成本合计：3.05 USD（计入 2 单；null 1 单未计入）", out
        )
        self.assertIn("- 输入 token：30000（已知 2 单；null 1 单）", out)
        self.assertIn("- 输出 token：8600（已知 2 单；null 1 单）", out)
        self.assertIn(
            "- 平均返工轮次：0.67 轮（返工合计 2 轮 / 3 单）", out
        )
        self.assertIn(
            "- 盲审命中率：66.7%（有命中 2 单 / 总单数 3 单；"
            "真命中合计 3 条）",
            out,
        )
        self.assertIn("按施工模型分组：", out)
        self.assertIn(
            "- deepseek / deepseek-harness：2 单；耗时 105 分钟；"
            "已知成本：3.05 USD（计入 2 单；null 0 单未计入）；"
            "平均返工 0.50 轮；盲审命中率 50.0%（1/2 单）；真命中 2 条",
            out,
        )
        self.assertIn(
            "- workbuddy / workbuddy-code：1 单；耗时 30 分钟；"
            "已知成本：无已知值（计入 0 单；null 1 单未计入）；"
            "平均返工 1.00 轮；盲审命中率 100.0%（1/1 单）；真命中 1 条",
            out,
        )

    def test_null_cost_excluded_from_total_and_counted_separately(self):
        text = _jsonl(
            [
                _row(id="order-0001", cost_usd=2.5, rework_rounds=0),
                _row(
                    id="order-0002",
                    cost_usd=None,
                    input_tokens=None,
                    output_tokens=None,
                    rework_rounds=1,
                    review_hits=2,
                ),
                _row(id="order-0003", cost_usd=4.5, rework_rounds=0),
            ]
        )
        result = self.run_tool_text(text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "- 已知成本合计：7.00 USD（计入 2 单；null 1 单未计入）",
            result.stdout,
        )
        self.assertIn("- 输入 token：200（已知 2 单；null 1 单）", result.stdout)
        self.assertIn("- 输出 token：100（已知 2 单；null 1 单）", result.stdout)
        self.assertIn(
            "- 盲审命中率：33.3%（有命中 1 单 / 总单数 3 单；"
            "真命中合计 2 条）",
            result.stdout,
        )

    def test_zero_cost_is_counted_as_known_not_null(self):
        text = _jsonl([_row(cost_usd=0)])
        result = self.run_tool_text(text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "- 已知成本合计：0.00 USD（计入 1 单；null 0 单未计入）",
            result.stdout,
        )

    def test_all_costs_null_reports_no_known_value(self):
        text = _jsonl(
            [
                _row(id="order-0001", cost_usd=None),
                _row(id="order-0002", cost_usd=None),
            ]
        )
        result = self.run_tool_text(text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "- 已知成本合计：无已知值（计入 0 单；null 2 单未计入）",
            result.stdout,
        )

    def test_bad_json_line_reports_line_number_and_exit_nonzero(self):
        text = _jsonl([_row()]) + "{not valid json\n"
        result = self.run_tool_text(text)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("第 2 行", result.stderr)
        self.assertIn("不是合法 JSON", result.stderr)
        self.assertNotIn("总单数", result.stdout)

    def test_missing_required_field_reports_readable_error(self):
        row = _row()
        del row["task"]
        result = self.run_tool_text(_jsonl([row]))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("第 1 行", result.stderr)
        self.assertIn("缺少必填字段：task", result.stderr)

    def test_invalid_values_report_readable_errors(self):
        row = _row(
            id="",
            date="2026-13-40",
            duration_minutes=-5,
            input_tokens=1.5,
            cost_usd="free",
            rework_rounds=True,
            review_hits=-1,
            verdict="unknown",
        )
        result = self.run_tool_text(_jsonl([row]))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("第 1 行", result.stderr)
        self.assertIn("id 必须是非空字符串", result.stderr)
        self.assertIn("date 不是有效日期", result.stderr)
        self.assertIn("duration_minutes 不能为负数", result.stderr)
        self.assertIn("input_tokens 必须是整数", result.stderr)
        self.assertIn("cost_usd 必须是数字", result.stderr)
        self.assertIn("rework_rounds 必须是数字", result.stderr)
        self.assertIn("review_hits 不能为负数", result.stderr)
        self.assertIn("verdict 非法", result.stderr)
        self.assertIn("pass / rework / fail", result.stderr)

    def test_non_object_line_reports_error(self):
        result = self.run_tool_text('["not", "an", "object"]\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("第 1 行", result.stderr)
        self.assertIn("每行必须是 JSON 对象", result.stderr)

    def test_duplicate_id_reports_error(self):
        text = _jsonl([_row(id="order-0001"), _row(id="order-0001")])
        result = self.run_tool_text(text)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("第 2 行", result.stderr)
        self.assertIn("id 重复", result.stderr)

    def test_blank_lines_are_ignored(self):
        text = "\n" + _jsonl([_row()]) + "\n\n"
        result = self.run_tool_text(text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("- 总单数：1 单", result.stdout)

    def test_empty_ledger_reports_zero_orders(self):
        result = self.run_tool_text("\n\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("- 总单数：0 单", result.stdout)
        self.assertIn("- 平均返工轮次：0.00 轮", result.stdout)
        self.assertIn("- 盲审命中率：0.0%", result.stdout)
        self.assertIn("- （无记录）", result.stdout)

    def test_missing_ledger_file_reports_readable_error(self):
        result = self.run_tool_path(REPO_ROOT / "does-not-exist-ledger.jsonl")
        self.assertEqual(result.returncode, 2)
        self.assertIn("找不到账本文件", result.stderr)


if __name__ == "__main__":
    unittest.main()
