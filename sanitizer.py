"""
sanitizer.py - --safe-mode 민감정보 마스킹 및 diff 전송량 제한 모듈

[실생활 비유]
- 이 파일은 외부 AI 서버로 택배(diff)를 보내기 전 검사하는 '보안 검문소'입니다.
- 실수로 코드에 들어간 API 키, 이메일, 전화번호를 검은 매직(`[MASKED]`)으로 가려주고,
  너무 거대한 diff를 보내 비용이 폭탄처럼 나오지 않도록 파일 수와 줄 수를 제한합니다.
"""

from __future__ import annotations

from dataclasses import dataclass
import re


# [1구역] 기본 제한 설정 상수
DEFAULT_MAX_FILES = 10
DEFAULT_MAX_LINES = 200


# [2구역] 민감정보 탐지 정규표현식 패턴 목록
# - 각 항목은 (패턴 이름, 정규식, 치환 문자열) 형태입니다.
_SENSITIVE_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    # OpenAI API 키 (sk-..., sk-proj-...)
    ("openai_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"), "[MASKED]"),
    # Google / Gemini API 키 (AIza...)
    ("google_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[MASKED]"),
    # GitHub Personal Access Token (ghp_, gho_, ghu_, ghs_, ghr_)
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "[MASKED]"),
    # AWS Access Key ID (AKIA...)
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[MASKED]"),
    # Slack Bot/User Token (xoxb-, xoxp- 등)
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"), "[MASKED]"),
    # HTTP Authorization Bearer 토큰
    ("bearer_token", re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/-]{15,}"), r"\1[MASKED]"),
    # 일반 변수 할당 및 헤더 형태의 시크릿 (예: API_KEY="...", x-api-key: ..., password: ...)
    (
        "generic_secret",
        re.compile(
            r"""(?i)\b(x-api-key|api[_-]?key|secret[_-]?key|access[_-]?token|password|passwd)\b(\s*[:=]\s*['"]?)([A-Za-z0-9_./+=-]{8,})(['"]?)"""
        ),
        r"\1\2[MASKED]\4",
    ),
    # 이메일 주소 (예: user@example.com)
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[MASKED]",
    ),
    # 한국 및 국제 전화번호 (예: 010-1234-5678, 02-123-4567, +82-10-1234-5678)
    (
        "phone",
        re.compile(r"(?:\+82[-.\s]?|0)(?:1[016789]|2|[3-6][1-5])[-.\s]?\d{3,4}[-.\s]?\d{4}\b"),
        "[MASKED]",
    ),
]


# [3구역] 정제 결과를 담는 데이터 상자
@dataclass
class SanitizeResult:
    text: str
    masked_count: int
    original_file_count: int
    kept_file_count: int
    original_line_count: int
    kept_line_count: int
    was_truncated: bool


# [4구역] 민감정보 마스킹 함수
def mask_sensitive_info(text: str) -> tuple[str, int]:
    """
    텍스트 내 API Key, 토큰, 이메일, 전화번호를 `[MASKED]`로 치환합니다.
    반환값: (마스킹된 텍스트, 총 마스킹 건수)
    """
    masked_text = text
    total_count = 0

    for _name, pattern, replacement in _SENSITIVE_PATTERNS:
        masked_text, count = pattern.subn(replacement, masked_text)
        total_count += count

    return masked_text, total_count


# [5구역] diff 전송량 제한 함수 (파일 개수 + 총 줄 수)
def limit_diff_size(
    diff_text: str,
    max_files: int = DEFAULT_MAX_FILES,
    max_lines: int = DEFAULT_MAX_LINES,
) -> tuple[str, int, int, int, int, bool]:
    """
    diff 텍스트가 너무 클 때 최대 파일 수(기본 10개)와 최대 줄 수(기본 200줄)로 자릅니다.
    반환값: (제한된 텍스트, 원본 파일 수, 유지 파일 수, 원본 줄 수, 유지 줄 수, 잘림 여부)
    """
    if not diff_text:
        return "", 0, 0, 0, 0, False

    was_truncated = False

    # 1단계: `diff --git ` 기준으로 파일별 블록을 분리해 파일 개수 제한 적용
    if "diff --git " in diff_text:
        parts = re.split(r"(?=^diff --git )", diff_text, flags=re.MULTILINE)
        file_blocks = [part for part in parts if part.strip()]
        original_file_count = len(file_blocks)

        if original_file_count > max_files:
            file_blocks = file_blocks[:max_files]
            was_truncated = True

        kept_file_count = len(file_blocks)
        limited_text = "\n".join(block.rstrip("\n") for block in file_blocks)
    else:
        original_file_count = 1
        kept_file_count = 1
        limited_text = diff_text

    # 2단계: 전체 줄 수 제한 적용
    lines = limited_text.splitlines()
    original_line_count = len(diff_text.splitlines())

    if len(lines) > max_lines:
        lines = lines[:max_lines]
        was_truncated = True

    kept_line_count = len(lines)
    final_text = "\n".join(lines)

    if was_truncated:
        final_text += (
            f"\n\n... [SAFE-MODE TRUNCATED: 최대 {max_files}개 파일 / {max_lines}줄 제한 적용]"
        )

    return (
        final_text,
        original_file_count,
        kept_file_count,
        original_line_count,
        kept_line_count,
        was_truncated,
    )


# [6구역] 통합 진입 함수: --safe-mode 실행 시 호출
def sanitize_diff(
    diff_text: str,
    max_files: int = DEFAULT_MAX_FILES,
    max_lines: int = DEFAULT_MAX_LINES,
) -> SanitizeResult:
    """
    1) diff 전송량을 제한하고,
    2) 민감정보(API Key, 이메일, 전화번호 등)를 `[MASKED]`로 치환합니다.
    """
    (
        limited_text,
        orig_files,
        kept_files,
        orig_lines,
        kept_lines,
        was_truncated,
    ) = limit_diff_size(diff_text, max_files=max_files, max_lines=max_lines)

    masked_text, masked_count = mask_sensitive_info(limited_text)

    return SanitizeResult(
        text=masked_text,
        masked_count=masked_count,
        original_file_count=orig_files,
        kept_file_count=kept_files,
        original_line_count=orig_lines,
        kept_line_count=kept_lines,
        was_truncated=was_truncated,
    )
