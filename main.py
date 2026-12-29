"""
main.py - AI 기반 Git 커밋 메시지 & PR 초안 자동 생성기 CLI 진입점

[실생활 비유]
- 이 파일은 전체 팀원을 지휘하는 '오케스트라 지휘자'입니다.
- 사용자가 터미널에 입력한 명령어(`commit` 또는 `pr`, `--safe-mode`, `--temperature` 등)를 해석하고,
  1) `ai_client`로 API 키 확인
  2) `git_utils`로 Git 변경 사항 수집
  3) `sanitizer`로 민감정보 마스킹 및 전송량 제한(`--safe-mode`일 때)
  4) `prompt_builder`로 프롬프트 생성
  5) `ai_client`로 AI API 1회 호출
  6) `validator`로 결과 검증·후처리 및 터미널 출력
  순서대로 실행합니다. (원격 `git push`나 GitHub PR 생성은 수행하지 않고 초안만 출력합니다.)
"""

from __future__ import annotations

import argparse
import sys

from ai_client import AIClient, AIClientError, MissingApiKeyError, get_validated_api_key
from git_utils import GitRepositoryError, collect_git_changes
from prompt_builder import build_commit_prompts, build_pr_prompts
from sanitizer import DEFAULT_MAX_FILES, DEFAULT_MAX_LINES, sanitize_diff
from validator import (
    format_commit_output,
    format_pr_output,
    validate_commit_message,
    validate_pr_draft,
)


# [1구역] CLI 인자 파서 구성 (argparse)
def build_parser() -> argparse.ArgumentParser:
    """`commit`, `pr` 서브커맨드와 공통 AI/보안 옵션을 정의합니다."""
    # 공통 옵션 파서: commit, pr 두 서브커맨드 모두에 동일 옵션을 연결합니다.
    common_parser = argparse.ArgumentParser(add_help=False)
    common_parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="사용할 AI 모델명 (기본값: gpt-4o-mini, AIza 키 사용 시 gemini-2.0-flash 자동 선택)",
    )
    common_parser.add_argument(
        "--temperature",
        type=float,
        default=0.3,
        help="응답 창의성 조절 값 (0.0~2.0, 낮을수록 일관됨, 기본값: 0.3)",
    )
    common_parser.add_argument(
        "--max-tokens",
        type=int,
        default=500,
        help="AI 응답 최대 토큰 수 (기본값: 500)",
    )
    common_parser.add_argument(
        "--safe-mode",
        action="store_true",
        help=(
            f"민감정보(API Key, 이메일, 전화번호)를 [MASKED]로 치환하고 "
            f"diff 전송량을 최대 {DEFAULT_MAX_FILES}개 파일 / {DEFAULT_MAX_LINES}줄로 제한"
        ),
    )

    parser = argparse.ArgumentParser(
        prog="python main.py",
        description="AI 기반 Git 커밋 메시지 & PR 초안 자동 생성기 (CLI 전용)",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
        help="실행할 작업 선택 (commit 또는 pr)",
    )

    subparsers.add_parser(
        "commit",
        parents=[common_parser],
        help="현재 Git 변경 사항으로 커밋 메시지 초안 생성",
    )
    subparsers.add_parser(
        "pr",
        parents=[common_parser],
        help="현재 Git 변경 사항으로 PR 제목 및 본문 초안 생성",
    )

    return parser


# [2구역] 옵션 값 유효성 검증 함수
def _validate_cli_options(args: argparse.Namespace) -> None:
    """사용자가 잘못된 범위의 temperature나 max-tokens를 넣지 않았는지 사전 검사합니다."""
    if not (0.0 <= args.temperature <= 2.0):
        raise ValueError("--temperature 값은 0.0 이상 2.0 이하로 입력해 주세요.")
    if args.max_tokens < 50:
        raise ValueError("--max-tokens 값은 최소 50 이상으로 입력해 주세요.")


# [3구역] 메인 실행 파이프라인
def run_cli(argv: list[str] | None = None) -> int:
    """CLI 전체 흐름을 실행하고 종료 코드(0: 정상, 1: 오류)를 반환합니다."""
    parser = build_parser()
    args = parser.parse_args(argv)

    # 1단계: 옵션 범위 검증
    try:
        _validate_cli_options(args)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    # 2단계: AI_API_KEY 환경변수 사전 검증 (누락 시 exit code 1로 즉시 종료)
    try:
        api_key = get_validated_api_key()
    except MissingApiKeyError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    # 3단계: Git 변경 사항 수집
    try:
        changes = collect_git_changes()
    except GitRepositoryError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if not changes.has_changes:
        print("[INFO] 변경 사항이 없습니다. 커밋 메시지를 생성하지 않고 종료합니다.")
        return 0

    diff_to_send = changes.diff_text

    # 4단계: --safe-mode 활성화 시 민감정보 마스킹 및 전송량 제한 적용
    if args.safe_mode:
        sanitized = sanitize_diff(
            diff_to_send,
            max_files=DEFAULT_MAX_FILES,
            max_lines=DEFAULT_MAX_LINES,
        )
        diff_to_send = sanitized.text
        print(
            f"[INFO] --safe-mode 적용: 민감정보 {sanitized.masked_count}건 마스킹, "
            f"파일 {sanitized.kept_file_count}/{sanitized.original_file_count}개, "
            f"줄 {sanitized.kept_line_count}/{sanitized.original_line_count}줄 전송"
        )

    # 5단계: 서브커맨드별 프롬프트 조립
    if args.command == "commit":
        system_prompt, user_prompt = build_commit_prompts(
            branch=changes.branch,
            status_short=changes.status_short,
            diff_text=diff_to_send,
            changed_files=changes.changed_files,
        )
    else:
        system_prompt, user_prompt = build_pr_prompts(
            branch=changes.branch,
            status_short=changes.status_short,
            diff_text=diff_to_send,
            changed_files=changes.changed_files,
        )

    # 6단계: AI API 1회 호출
    client = AIClient(api_key=api_key)
    try:
        raw_response = client.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model=args.model,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
        )
    except AIClientError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    # 7단계: 출력 형식 검증·후처리 및 터미널 구분선 출력
    if args.command == "commit":
        commit_message = validate_commit_message(raw_response, changes.changed_files)
        print()
        print(format_commit_output(commit_message))
    else:
        pr_title, pr_body = validate_pr_draft(raw_response, changes.changed_files)
        print()
        print(format_pr_output(pr_title, pr_body))

    return 0


# [4구역] 스크립트 직접 실행 진입점
if __name__ == "__main__":
    # Windows 콘솔 환경에서 UTF-8 한글 출력 깨짐 방지
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(run_cli())
