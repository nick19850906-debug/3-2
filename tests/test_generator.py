"""
tests/test_generator.py - 과제 3-2 핵심 모듈 및 CLI 흐름 단위 테스트

외부 네트워크(AI API) 호출 없이 모든 요구사항(API Key 누락, 변경 없음, --safe-mode 마스킹/제한,
커밋/PR 후처리 검증, 401/429 예외 분기, 1회 호출 제한)을 자동으로 검증합니다.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock
import urllib.error

import ai_client
import git_utils
import main
import prompt_builder
import sanitizer
import validator


class TestSanitizer(unittest.TestCase):
    """--safe-mode 민감정보 마스킹 및 diff 전송량 제한 검증"""

    def test_masks_api_keys_email_and_phone(self) -> None:
        raw = (
            'OPENAI="sk-proj-1234567890abcdefghij123456"\n'
            'GEMINI="AIzaSyD1234567890abcdefghijklmno"\n'
            "contact: dev.user@example.com\n"
            "phone: 010-1234-5678\n"
        )
        masked, count = sanitizer.mask_sensitive_info(raw)

        self.assertGreaterEqual(count, 4)
        self.assertNotIn("sk-proj-", masked)
        self.assertNotIn("AIzaSyD", masked)
        self.assertNotIn("dev.user@example.com", masked)
        self.assertNotIn("010-1234-5678", masked)
        self.assertIn("[MASKED]", masked)

    def test_masks_x_api_key_header(self) -> None:
        raw = 'curl https://copa.codyssey.kr/v1/messages -H "x-api-key: virtual-secret-123456"\n'
        masked, count = sanitizer.mask_sensitive_info(raw)

        self.assertGreaterEqual(count, 1)
        self.assertNotIn("virtual-secret-123456", masked)
        self.assertIn("x-api-key: [MASKED]", masked)

    def test_limits_files_and_lines(self) -> None:
        blocks = [
            f"diff --git a/file{i}.py b/file{i}.py\n" + "\n".join(f"+line {j}" for j in range(30))
            for i in range(12)
        ]
        huge_diff = "\n".join(blocks)

        result = sanitizer.sanitize_diff(huge_diff, max_files=10, max_lines=200)
        self.assertTrue(result.was_truncated)
        self.assertEqual(result.original_file_count, 12)
        self.assertEqual(result.kept_file_count, 10)
        self.assertEqual(result.kept_line_count, 200)
        self.assertIn("SAFE-MODE TRUNCATED", result.text)


class TestValidator(unittest.TestCase):
    """커밋 메시지 및 PR 초안 검증·후처리 로직 검증"""

    def test_commit_truncates_long_title_and_adds_body(self) -> None:
        long_title = "feat: " + "아주긴커밋제목테스트" * 12
        validated = validator.validate_commit_message(long_title, ["main.py", "sanitizer.py"])
        lines = validated.splitlines()

        self.assertLessEqual(len(lines[0]), validator.COMMIT_TITLE_MAX_LEN)
        self.assertIn("main.py", validated)

        formatted = validator.format_commit_output(validated)
        self.assertIn("-- Commit Message ---", formatted)

    def test_pr_enforces_title_limit_and_required_sections(self) -> None:
        raw_pr = (
            "TITLE: " + "매우긴PR제목입니다" * 15 + "\n\n"
            "## Why\n"
            "성능 개선 필요\n"
        )
        title, body = validator.validate_pr_draft(raw_pr, ["ai_client.py"])

        self.assertLessEqual(len(title), validator.PR_TITLE_MAX_LEN)
        self.assertIn("## Why\n- 성능 개선 필요", body)
        self.assertIn("## What\n- ", body)
        self.assertIn("## How to Test\n- ", body)

        formatted = validator.format_pr_output(title, body)
        self.assertIn("-- PR Title ---", formatted)
        self.assertIn("-- PR Body ---", formatted)


class TestAIClient(unittest.TestCase):
    """API Key 사전 검증, 1회 호출 제한, HTTP 401/429 예외 분기 검증"""

    def test_missing_api_key_raises_exact_message(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ai_client.MissingApiKeyError) as ctx:
                ai_client.get_validated_api_key()
            self.assertIn("[ERROR] AI_API_KEY 환경변수가 설정되지 않았습니다.", str(ctx.exception))
            self.assertIn('예) export AI_API_KEY="YOUR_KEY"', str(ctx.exception))

    def test_http_401_and_429_branching(self) -> None:
        for status_code, expected_text in [(401, "인증에 실패"), (429, "요청 한도를 초과")]:
            client = ai_client.AIClient(api_key="sk-test-key-12345678901234567890")
            err = urllib.error.HTTPError(
                url="https://api.openai.com/v1/chat/completions",
                code=status_code,
                msg="Error",
                hdrs=None,
                fp=io.BytesIO(b'{"error": {"message": "mock error"}}'),
            )
            with mock.patch("urllib.request.urlopen", side_effect=err):
                with self.assertRaises(ai_client.AIClientError) as ctx:
                    client.generate("sys", "usr")
                self.assertIn(expected_text, str(ctx.exception))

    def test_single_call_guard(self) -> None:
        client = ai_client.AIClient(api_key="virtual-test-key-1234567890")
        mock_body = json.dumps(
            {"content": [{"type": "text", "text": "feat: 테스트"}]}
        ).encode("utf-8")

        class _FakeResponse:
            def __enter__(self) -> _FakeResponse:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self) -> bytes:
                return mock_body

        with mock.patch("urllib.request.urlopen", return_value=_FakeResponse()):
            result = client.generate("sys", "usr")
            self.assertEqual(result, "feat: 테스트")
            self.assertEqual(client.call_count, 1)

            with self.assertRaises(ai_client.AIClientError):
                client.generate("sys", "usr")

    def test_resolve_endpoint_url_for_copa_base_urls(self) -> None:
        self.assertEqual(
            ai_client.resolve_endpoint_url("https://copa.codyssey.kr", "anthropic"),
            "https://copa.codyssey.kr/v1/messages",
        )
        self.assertEqual(
            ai_client.resolve_endpoint_url("https://copa.codyssey.kr/v1", "anthropic"),
            "https://copa.codyssey.kr/v1/messages",
        )
        self.assertEqual(
            ai_client.resolve_endpoint_url("https://copa.codyssey.kr", "openai"),
            "https://copa.codyssey.kr/v1/chat/completions",
        )
        self.assertEqual(
            ai_client.resolve_endpoint_url("https://copa.codyssey.kr/v1", "openai"),
            "https://copa.codyssey.kr/v1/chat/completions",
        )

    def test_default_anthropic_messages_api_call(self) -> None:
        captured: dict[str, object] = {}
        mock_body = json.dumps(
            {"content": [{"type": "text", "text": "feat: COPA 연동"}]}
        ).encode("utf-8")

        class _FakeResponse:
            def __enter__(self) -> _FakeResponse:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self) -> bytes:
                return mock_body

        def _fake_urlopen(req: object, timeout: int = 30) -> _FakeResponse:
            captured["url"] = req.full_url
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResponse()

        client = ai_client.AIClient(api_key="virtual-test-key")
        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            result = client.generate("시스템 규칙", "유저 diff", max_tokens=256)

        self.assertEqual(result, "feat: COPA 연동")
        self.assertEqual(captured["url"], "https://copa.codyssey.kr/v1/messages")
        headers = captured["headers"]
        self.assertEqual(headers["x-api-key"], "virtual-test-key")
        self.assertEqual(headers["anthropic-version"], "2023-06-01")
        body = captured["body"]
        self.assertEqual(body["model"], "claude-sonnet-4")
        self.assertEqual(body["max_tokens"], 256)
        self.assertEqual(body["system"], "시스템 규칙")
        self.assertEqual(body["messages"], [{"role": "user", "content": "유저 diff"}])

    def test_openai_compatible_copa_call(self) -> None:
        captured: dict[str, object] = {}
        mock_body = json.dumps(
            {"choices": [{"message": {"content": "feat: OpenAI 호환"}}]}
        ).encode("utf-8")

        class _FakeResponse:
            def __enter__(self) -> _FakeResponse:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self) -> bytes:
                return mock_body

        def _fake_urlopen(req: object, timeout: int = 30) -> _FakeResponse:
            captured["url"] = req.full_url
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            return _FakeResponse()

        client = ai_client.AIClient(api_key="virtual-test-key")
        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            result = client.generate("시스템 규칙", "유저 diff", model="gpt-4o-mini")

        self.assertEqual(result, "feat: OpenAI 호환")
        self.assertEqual(captured["url"], "https://copa.codyssey.kr/v1/chat/completions")
        self.assertEqual(captured["headers"]["authorization"], "Bearer virtual-test-key")


class TestGitUtilsAndCLI(unittest.TestCase):
    """Git 유틸리티 및 CLI 전체 흐름(누락 키 / 변경 없음 / 정상 commit & pr) 검증"""

    def test_cli_missing_api_key_exits_with_1(self) -> None:
        buf_err = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch("sys.stderr", buf_err):
                exit_code = main.run_cli(["commit"])
        self.assertEqual(exit_code, 1)
        self.assertIn("[ERROR] AI_API_KEY 환경변수가 설정되지 않았습니다.", buf_err.getvalue())

    def test_cli_no_changes_exits_with_0_and_exact_info(self) -> None:
        empty_changes = git_utils.GitChanges(
            branch="main",
            status_short="",
            changed_files=[],
            diff_text="",
            has_changes=False,
        )
        buf_out = io.StringIO()
        with mock.patch.dict(os.environ, {"AI_API_KEY": "sk-dummy-key-1234567890123456"}):
            with mock.patch("main.collect_git_changes", return_value=empty_changes):
                with mock.patch("sys.stdout", buf_out):
                    exit_code = main.run_cli(["commit"])
        self.assertEqual(exit_code, 0)
        self.assertIn(
            "[INFO] 변경 사항이 없습니다. 커밋 메시지를 생성하지 않고 종료합니다.",
            buf_out.getvalue(),
        )

    def test_cli_pr_end_to_end_with_mock_api(self) -> None:
        sample_changes = git_utils.GitChanges(
            branch="feat/cli",
            status_short=" M main.py",
            changed_files=["main.py"],
            diff_text="diff --git a/main.py b/main.py\n+email = 'test@example.com'\n",
            has_changes=True,
        )
        ai_reply = (
            "TITLE: feat: CLI 옵션 추가\n\n"
            "## Why\n- 사용자 편의성 개선\n\n"
            "## What\n- main.py 옵션 추가\n\n"
            "## How to Test\n- python main.py pr 실행\n"
        )
        buf_out = io.StringIO()
        with mock.patch.dict(os.environ, {"AI_API_KEY": "sk-dummy-key-1234567890123456"}):
            with mock.patch("main.collect_git_changes", return_value=sample_changes):
                with mock.patch.object(ai_client.AIClient, "generate", return_value=ai_reply):
                    with mock.patch("sys.stdout", buf_out):
                        exit_code = main.run_cli(["pr", "--safe-mode", "--temperature", "0.2"])

        output = buf_out.getvalue()
        self.assertEqual(exit_code, 0)
        self.assertIn("--safe-mode 적용: 민감정보 1건 마스킹", output)
        self.assertIn("-- PR Title ---", output)
        self.assertIn("-- PR Body ---", output)
        self.assertIn("## Why", output)
        self.assertIn("## What", output)
        self.assertIn("## How to Test", output)

    def test_git_utils_on_real_temp_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            subprocess.run(["git", "init"], cwd=tmpdir, capture_output=True, check=True)
            changes_empty = git_utils.collect_git_changes(cwd=tmpdir)
            self.assertFalse(changes_empty.has_changes)

            sample_file = os.path.join(tmpdir, "hello.py")
            with open(sample_file, "w", encoding="utf-8") as fh:
                fh.write("print('hello')\n")

            changes_dirty = git_utils.collect_git_changes(cwd=tmpdir)
            self.assertTrue(changes_dirty.has_changes)
            self.assertIn("hello.py", changes_dirty.changed_files)


class TestPromptBuilder(unittest.TestCase):
    """commit / pr 프롬프트 분기 검증"""

    def test_prompts_contain_expected_instructions(self) -> None:
        c_sys, c_usr = prompt_builder.build_commit_prompts("main", " M a.py", "+x=1", ["a.py"])
        self.assertIn("72자", c_sys)
        self.assertIn("a.py", c_usr)

        p_sys, p_usr = prompt_builder.build_pr_prompts("main", " M a.py", "+x=1", ["a.py"])
        self.assertIn("## Why", p_sys)
        self.assertIn("## What", p_sys)
        self.assertIn("## How to Test", p_sys)
        self.assertIn("80자", p_sys)
        self.assertIn("a.py", p_usr)


if __name__ == "__main__":
    unittest.main()
