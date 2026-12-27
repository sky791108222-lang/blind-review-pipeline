import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL = REPO_ROOT / "tools" / "review_pack.py"
FIRST_ORDER_TICKET = REPO_ROOT / "docs" / "plans" / "2026-12-27-first-order.md"

SAMPLE_TICKET = """\
# 工单：示例工单

## 目标

示例目标：验证盲审包三节齐全。

## 验收标准

- [ ] 示例验收项
"""

SAMPLE_DIFF = """\
diff --git a/examples/demo.txt b/examples/demo.txt
index 1111111..2222222 100644
--- a/examples/demo.txt
+++ b/examples/demo.txt
@@ -1 +1,2 @@
 原有内容
+新增内容
"""

SAMPLE_TESTS = """\
----------------------------------------------------------------------
Ran 17 tests in 0.012s

OK
"""


class ReviewPackTest(unittest.TestCase):
    def run_tool(self, args):
        return subprocess.run(
            [sys.executable, str(TOOL)] + [str(arg) for arg in args],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )

    def write_sample_files(self, tmp):
        base = Path(tmp)
        ticket = base / "ticket.md"
        diff = base / "changes.diff"
        tests = base / "test-output.txt"
        ticket.write_text(SAMPLE_TICKET, encoding="utf-8")
        diff.write_text(SAMPLE_DIFF, encoding="utf-8")
        tests.write_text(SAMPLE_TESTS, encoding="utf-8")
        return ticket, diff, tests

    def test_pack_has_three_sections_and_no_self_report_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            ticket, diff, tests = self.write_sample_files(tmp)
            result = self.run_tool(
                ["--ticket", ticket, "--diff", diff, "--tests", tests]
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertIn("# 盲审包：工单：示例工单", out)
        self.assertIn("明确不含施工者自述", out)
        self.assertIn("## 一、工单全文", out)
        self.assertIn("示例目标：验证盲审包三节齐全。", out)
        self.assertIn("- [ ] 示例验收项", out)
        self.assertIn("## 二、Diff", out)
        self.assertIn("+新增内容", out)
        self.assertIn("## 三、测试结果", out)
        self.assertIn("Ran 17 tests", out)
        self.assertIn("OK", out)

        # 固定三节，且没有任何标题是自述节。
        section_headings = re.findall(r"(?m)^## [一二三]、.+$", out)
        self.assertEqual(len(section_headings), 3)
        self.assertNotRegex(out, r"(?m)^#{1,6}[^\n]*自述")

    def test_works_with_first_order_ticket_and_sample_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            diff = base / "sample.diff"
            tests = base / "sample-tests.txt"
            diff.write_text(SAMPLE_DIFF, encoding="utf-8")
            tests.write_text(SAMPLE_TESTS, encoding="utf-8")
            result = self.run_tool(
                [
                    "--ticket",
                    FIRST_ORDER_TICKET,
                    "--diff",
                    diff,
                    "--tests",
                    tests,
                ]
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertIn("## 一、工单全文", out)
        self.assertIn("## 二、Diff", out)
        self.assertIn("## 三、测试结果", out)
        self.assertIn("第一单（本单，账本第 6 单）", out)
        self.assertIn("本地仓库骨架", out)
        self.assertIn("+新增内容", out)
        self.assertIn("Ran 17 tests", out)

    def test_out_writes_file_instead_of_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            ticket, diff, tests = self.write_sample_files(tmp)
            out_path = Path(tmp) / "nested" / "review-pack.md"
            result = self.run_tool(
                [
                    "--ticket",
                    ticket,
                    "--diff",
                    diff,
                    "--tests",
                    tests,
                    "--out",
                    out_path,
                ]
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(out_path.is_file())
            content = out_path.read_text(encoding="utf-8")
            self.assertIn("盲审包已写入", result.stdout)
            self.assertNotIn("## 二、Diff", result.stdout)
            self.assertIn("## 一、工单全文", content)
            self.assertIn("## 二、Diff", content)
            self.assertIn("## 三、测试结果", content)
            self.assertIn(SAMPLE_TICKET.strip(), content)

    def test_fence_handles_backticks_inside_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ticket = base / "ticket.md"
            diff = base / "changes.diff"
            tests = base / "tests.txt"
            ticket.write_text(SAMPLE_TICKET, encoding="utf-8")
            diff.write_text(
                "diff --git a/demo.md b/demo.md\n+```python\n+print('hi')\n+```\n",
                encoding="utf-8",
            )
            tests.write_text(SAMPLE_TESTS, encoding="utf-8")
            result = self.run_tool(
                ["--ticket", ticket, "--diff", diff, "--tests", tests]
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("````diff", result.stdout)
        self.assertIn("+```python", result.stdout)

    def test_missing_ticket_file_reports_readable_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, diff, tests = self.write_sample_files(tmp)
            result = self.run_tool(
                [
                    "--ticket",
                    Path(tmp) / "missing.md",
                    "--diff",
                    diff,
                    "--tests",
                    tests,
                ]
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("找不到工单文件", result.stderr)

    def test_missing_tests_file_reports_readable_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            ticket, diff, _ = self.write_sample_files(tmp)
            result = self.run_tool(
                [
                    "--ticket",
                    ticket,
                    "--diff",
                    diff,
                    "--tests",
                    Path(tmp) / "missing-tests.txt",
                ]
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("找不到测试结果文件", result.stderr)

    def test_diff_and_base_are_mutually_exclusive(self):
        with tempfile.TemporaryDirectory() as tmp:
            ticket, diff, tests = self.write_sample_files(tmp)
            result = self.run_tool(
                [
                    "--ticket",
                    ticket,
                    "--diff",
                    diff,
                    "--base",
                    "HEAD",
                    "--tests",
                    tests,
                ]
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("not allowed with argument", result.stderr)

    @unittest.skipUnless(shutil.which("git"), "需要 git 命令")
    def test_base_mode_generates_diff_including_untracked_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            subprocess.run(
                ["git", "init", "-q", str(repo)],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "-C", str(repo), "config", "user.email", "test@example.com"],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "-C", str(repo), "config", "user.name", "Test User"],
                check=True,
                capture_output=True,
                text=True,
            )
            tracked = repo / "tracked.txt"
            tracked.write_text("旧内容\n", encoding="utf-8")
            (repo / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
            subprocess.run(
                ["git", "-C", str(repo), "add", "tracked.txt", ".gitignore"],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "-C", str(repo), "commit", "-q", "-m", "init"],
                check=True,
                capture_output=True,
                text=True,
            )
            tracked.write_text("旧内容\n已修改内容\n", encoding="utf-8")
            (repo / "new_file.txt").write_text("未跟踪新文件内容\n", encoding="utf-8")
            (repo / "ignored.txt").write_text("被忽略内容\n", encoding="utf-8")

            ticket, _, tests = self.write_sample_files(tmp)
            result = self.run_tool(
                [
                    "--ticket",
                    ticket,
                    "--tests",
                    tests,
                    "--base",
                    "HEAD",
                    "--repo",
                    repo,
                ]
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertIn("## 二、Diff", out)
        self.assertIn("+已修改内容", out)
        self.assertIn("未跟踪新文件内容", out)
        self.assertIn("含 1 个未跟踪文件", out)
        self.assertNotIn("被忽略内容", out)

    @unittest.skipUnless(shutil.which("git"), "需要 git 命令")
    def test_invalid_base_ref_reports_readable_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            subprocess.run(
                ["git", "init", "-q", str(repo)],
                check=True,
                capture_output=True,
                text=True,
            )
            ticket, _, tests = self.write_sample_files(tmp)
            result = self.run_tool(
                [
                    "--ticket",
                    ticket,
                    "--tests",
                    tests,
                    "--base",
                    "does-not-exist",
                    "--repo",
                    repo,
                ]
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("git 执行失败", result.stderr)
        self.assertIn("--diff", result.stderr)

    def test_acceptance_checklist_is_extracted_and_matches_ticket(self):
        ticket_text = """\
# 工单：清单抽取测试

## 目标

验证验收清单节。

## 验收标准（逐项判定）

- [ ] 第一条：脚本 exit 0
- [ ] 第二条：输出包含关键字段
- [x] 第三条：全部测试通过

## 盲审与记账

- [ ] 不属于验收标准的条目
"""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ticket = base / "ticket.md"
            diff = base / "changes.diff"
            tests = base / "tests.txt"
            ticket.write_text(ticket_text, encoding="utf-8")
            diff.write_text(SAMPLE_DIFF, encoding="utf-8")
            tests.write_text(SAMPLE_TESTS, encoding="utf-8")
            result = self.run_tool(
                ["--ticket", ticket, "--diff", diff, "--tests", tests]
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertIn("## 验收清单", out)
        self.assertIn("逐条判定过/不过", out)
        checklist = out.split("## 验收清单", 1)[1].split("## 输出格式", 1)[0]
        entries = re.findall(r"(?m)^- \[ \] (.+)$", checklist)
        self.assertEqual(
            entries,
            [
                "第一条：脚本 exit 0",
                "第二条：输出包含关键字段",
                "第三条：全部测试通过",
            ],
        )
        self.assertNotIn("不属于验收标准的条目", checklist)

    def test_output_format_section_is_last_and_has_required_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            ticket, diff, tests = self.write_sample_files(tmp)
            result = self.run_tool(
                ["--ticket", ticket, "--diff", diff, "--tests", tests]
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertIn("## 输出格式", out)
        headings = re.findall(r"(?m)^## .+$", out)
        self.assertEqual(headings[-1], "## 输出格式")
        output_format = out.split("## 输出格式", 1)[1]
        self.assertIn("必须改", output_format)
        self.assertIn("建议", output_format)
        self.assertIn("文件:行号", output_format)
        self.assertIn("理由", output_format)
        self.assertLess(out.index("## 验收清单"), out.index("## 输出格式"))

    def test_lite_skips_checklist_but_keeps_output_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            ticket, diff, tests = self.write_sample_files(tmp)
            result = self.run_tool(
                ["--ticket", ticket, "--diff", diff, "--tests", tests, "--lite"]
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertNotIn("## 验收清单", out)
        self.assertNotIn("逐条判定过/不过", out)
        self.assertIn("## 输出格式", out)
        self.assertIn("必须改", out)
        self.assertIn("建议", out)
        self.assertIn("文件:行号", out)
        headings = re.findall(r"(?m)^## .+$", out)
        self.assertEqual(headings[-1], "## 输出格式")

    def test_ticket_without_acceptance_section_notes_no_checklist(self):
        ticket_text = """\
# 工单：无验收标准节

## 目标

验证无验收标准节时降级。

## 盲审与记账

- 不是验收清单。
"""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ticket = base / "ticket.md"
            diff = base / "changes.diff"
            tests = base / "tests.txt"
            ticket.write_text(ticket_text, encoding="utf-8")
            diff.write_text(SAMPLE_DIFF, encoding="utf-8")
            tests.write_text(SAMPLE_TESTS, encoding="utf-8")
            result = self.run_tool(
                ["--ticket", ticket, "--diff", diff, "--tests", tests]
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertNotIn("## 验收清单", out)
        self.assertIn("无清单", out)
        self.assertIn("验收标准", out)
        self.assertIn("## 输出格式", out)
        self.assertIn("明确不含施工者自述", out)


if __name__ == "__main__":
    unittest.main()
