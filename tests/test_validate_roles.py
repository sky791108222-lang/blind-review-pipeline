import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL = REPO_ROOT / "tools" / "validate_roles.py"
EXAMPLE = REPO_ROOT / "examples" / "roles.yaml"


def _seat_span(lines, seat):
    start = None
    for idx, line in enumerate(lines):
        if re.match(rf"^  {re.escape(seat)}:\s*$", line):
            start = idx
            break
    if start is None:
        raise AssertionError(f"未找到席位 {seat}")
    end = len(lines)
    for idx in range(start + 1, len(lines)):
        line = lines[idx]
        if line and not line.startswith(" "):
            end = idx
            break
        if re.match(r"^  [A-Za-z0-9_.-]+:", line):
            end = idx
            break
    return start, end


def _set_seat_fields(text, seat, updates):
    lines = text.splitlines()
    start, end = _seat_span(lines, seat)
    found = set()
    new_lines = []
    for idx, line in enumerate(lines):
        if start < idx < end:
            replaced = False
            for field, value in updates.items():
                if re.match(rf"^    {re.escape(field)}:", line):
                    new_lines.append(f"    {field}: {value}")
                    found.add(field)
                    replaced = True
                    break
            if replaced:
                continue
        new_lines.append(line)
    missing = set(updates) - found
    if missing:
        raise AssertionError(f"席位 {seat} 缺少字段：{sorted(missing)}")
    return "\n".join(new_lines) + "\n"


def _remove_field(text, seat, field):
    lines = text.splitlines()
    start, end = _seat_span(lines, seat)
    removed = False
    new_lines = []
    for idx, line in enumerate(lines):
        if start < idx < end and re.match(rf"^    {re.escape(field)}:", line):
            removed = True
            continue
        new_lines.append(line)
    if not removed:
        raise AssertionError(f"席位 {seat} 缺少字段 {field}")
    return "\n".join(new_lines) + "\n"


def _remove_seat(text, seat):
    lines = text.splitlines()
    start, end = _seat_span(lines, seat)
    return "\n".join(lines[:start] + lines[end:]) + "\n"


def _set_allow_same_provider(text, enabled):
    value = "true" if enabled else "false"
    new_text, count = re.subn(
        r"(?m)^allow_same_provider:.*$",
        f"allow_same_provider: {value}",
        text,
        count=1,
    )
    if count != 1:
        raise AssertionError("未找到 allow_same_provider 顶层字段")
    return new_text


class ValidateRolesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example_text = EXAMPLE.read_text(encoding="utf-8")

    def run_validator_text(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roles.yaml"
            path.write_text(text, encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(TOOL), str(path)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )

    def run_validator_path(self, path):
        return subprocess.run(
            [sys.executable, str(TOOL), str(path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )

    def test_example_config_passes(self):
        result = self.run_validator_path(EXAMPLE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("校验通过", result.stdout)
        self.assertIn("5 个席位", result.stdout)
        self.assertNotIn("警告", result.stderr)

    def test_missing_config_file_reports_readable_error(self):
        result = self.run_validator_path(REPO_ROOT / "does-not-exist-roles.yaml")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("找不到配置文件", result.stderr)

    def test_designer_reviewer_same_provider_fails(self):
        text = _set_seat_fields(
            self.example_text,
            "reviewer",
            {
                "provider": "gemini",
                "model": "gemini-neon",
                "entry": "api",
                "command": '"api 调用盲审"',
            },
        )
        result = self.run_validator_text(text)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("分离校验失败", result.stderr)
        self.assertIn("designer", result.stderr)
        self.assertIn("reviewer", result.stderr)
        self.assertIn("gemini", result.stderr)

    def test_builder_reviewer_same_provider_fails(self):
        text = _set_seat_fields(
            self.example_text,
            "reviewer",
            {
                "provider": "deepseek",
                "model": "deepseek-harness",
                "entry": "headless-cli",
                "command": '"headless 调用盲审"',
            },
        )
        result = self.run_validator_text(text)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("分离校验失败", result.stderr)
        self.assertIn("builder", result.stderr)
        self.assertIn("reviewer", result.stderr)
        self.assertIn("deepseek", result.stderr)

    def test_same_provider_different_tier_fails_by_default(self):
        text = _set_seat_fields(
            self.example_text,
            "reviewer",
            {
                "provider": "gemini",
                "model": "gemini-flash",
                "entry": "api",
                "command": '"api 调用盲审"',
            },
        )
        result = self.run_validator_text(text)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("分离校验失败", result.stderr)
        self.assertIn("designer", result.stderr)
        self.assertIn("gemini-neon", result.stderr)
        self.assertIn("gemini-flash", result.stderr)
        self.assertIn("同家不同档", result.stderr)
        self.assertIn("allow_same_provider", result.stderr)

    def test_allow_same_provider_true_passes_with_warning(self):
        text = _set_seat_fields(
            self.example_text,
            "reviewer",
            {
                "provider": "gemini",
                "model": "gemini-flash",
                "entry": "api",
                "command": '"api 调用盲审"',
            },
        )
        text = _set_allow_same_provider(text, True)
        result = self.run_validator_text(text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("校验通过", result.stdout)
        self.assertIn("警告", result.stderr)
        self.assertIn("gemini", result.stderr)
        self.assertIn("allow_same_provider", result.stderr)

    def test_allow_same_provider_must_be_boolean(self):
        text = _set_allow_same_provider(self.example_text, True)
        text = text.replace("allow_same_provider: true", "allow_same_provider: yes")
        result = self.run_validator_text(text)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("allow_same_provider", result.stderr)

    def test_swap_builder_and_reviewer_combo_passes(self):
        text = _set_seat_fields(
            self.example_text,
            "builder",
            {
                "provider": "workbuddy",
                "model": "workbuddy-code",
                "entry": "headless-cli",
                "command": '"workbuddy-code --workdir {workdir} --ticket {ticket}"',
            },
        )
        text = _set_seat_fields(
            text,
            "reviewer",
            {
                "provider": "glm",
                "model": "glm-4-plus",
                "entry": "api",
                "command": '"api 盲审：{review_pack}"',
            },
        )
        result = self.run_validator_text(text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("校验通过", result.stdout)

    def test_swap_reviewer_to_gemini_with_designer_moved_passes(self):
        text = _set_seat_fields(
            self.example_text,
            "designer",
            {
                "provider": "claude-code",
                "model": "claude-sonnet",
                "entry": "headless-cli",
                "command": '"claude-code --workdir {workdir} --ticket {ticket}"',
            },
        )
        text = _set_seat_fields(
            text,
            "builder",
            {
                "provider": "workbuddy",
                "model": "workbuddy-code",
                "entry": "headless-cli",
                "command": '"workbuddy-code --workdir {workdir} --ticket {ticket}"',
            },
        )
        text = _set_seat_fields(
            text,
            "reviewer",
            {
                "provider": "gemini",
                "model": "gemini-flash",
                "entry": "api",
                "command": '"api 盲审：{review_pack}"',
            },
        )
        result = self.run_validator_text(text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("校验通过", result.stdout)

    def test_missing_any_seat_fails(self):
        for seat in ("owner", "coordinator", "designer", "builder", "reviewer"):
            with self.subTest(seat=seat):
                text = _remove_seat(self.example_text, seat)
                result = self.run_validator_text(text)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("缺少席位", result.stderr)
                self.assertIn(seat, result.stderr)

    def test_missing_required_field_fails(self):
        for field in (
            "provider",
            "model",
            "entry",
            "command",
            "budget_usd_per_task",
        ):
            with self.subTest(field=field):
                text = _remove_field(self.example_text, "builder", field)
                result = self.run_validator_text(text)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("缺少必填字段", result.stderr)
                self.assertIn(field, result.stderr)
                self.assertIn("builder", result.stderr)

    def test_invalid_entry_fails(self):
        text = _set_seat_fields(
            self.example_text,
            "reviewer",
            {"entry": "shell"},
        )
        result = self.run_validator_text(text)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("entry 非法", result.stderr)
        self.assertIn("shell", result.stderr)
        self.assertIn("orca / headless-cli / api / manual", result.stderr)

    def test_negative_budget_fails(self):
        text = _set_seat_fields(self.example_text, "builder", {"budget_usd_per_task": "-1"})
        result = self.run_validator_text(text)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("budget_usd_per_task", result.stderr)
        self.assertIn("负数", result.stderr)

    def test_non_numeric_budget_fails(self):
        text = _set_seat_fields(
            self.example_text,
            "builder",
            {"budget_usd_per_task": '"five"'},
        )
        result = self.run_validator_text(text)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("budget_usd_per_task", result.stderr)
        self.assertIn("必须是数字", result.stderr)

    def test_malformed_config_reports_readable_line_error(self):
        result = self.run_validator_text(
            "version: 1\nallow_same_provider: false\nseats:\n  owner:\n\tprovider: human\n"
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("配置解析失败", result.stderr)
        self.assertIn("第 5 行", result.stderr)
        self.assertIn("Tab", result.stderr)

    def test_missing_allow_same_provider_defaults_to_false(self):
        text = self.example_text.replace("allow_same_provider: false\n", "")
        text = _set_seat_fields(
            text,
            "reviewer",
            {
                "provider": "gemini",
                "model": "gemini-flash",
                "entry": "api",
                "command": '"api 调用盲审"',
            },
        )
        result = self.run_validator_text(text)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("分离校验失败", result.stderr)

    def test_unknown_extra_seat_is_validated(self):
        text = self.example_text.replace(
            "seats:\n",
            "seats:\n  observer:\n    provider: glm\n    model: glm-4-plus\n"
            "    entry: api\n    command: \"旁听\"\n    budget_usd_per_task: 1\n",
            1,
        )
        result = self.run_validator_text(text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("6 个席位", result.stdout)


if __name__ == "__main__":
    unittest.main()
