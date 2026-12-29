"""
prompt_builder.py - commit / pr 용 시스템·유저 프롬프트 생성 모듈

[실생활 비유]
- 이 파일은 AI에게 업무 지시서를 써주는 '기획자'입니다.
- 커밋 메시지가 필요할 때와 PR 초안이 필요할 때 서로 다른 양식과 규칙을
  명확하게 지시하여, AI가 엉뚱한 형식으로 답하지 않도록 유도합니다.
"""

from __future__ import annotations


# [1구역] 커밋 메시지 생성용 프롬프트 조립 함수
def build_commit_prompts(
    branch: str,
    status_short: str,
    diff_text: str,
    changed_files: list[str],
) -> tuple[str, str]:
    """
    커밋 메시지 생성용 (system_prompt, user_prompt) 튜플을 반환합니다.
    """
    system_prompt = (
        "당신은 실무 경험이 풍부한 시니어 소프트웨어 엔지니어입니다.\n"
        "제공된 Git 변경 사항을 분석해 명확하고 간결한 Git 커밋 메시지를 작성하세요.\n\n"
        "[필수 출력 규칙]\n"
        "1. 첫 번째 줄은 커밋 제목 1줄만 작성합니다. (50자 이내 권장, 최대 72자 엄수)\n"
        "   예: feat: 로그인 입력값 검증 로직 추가\n"
        "2. 두 번째 줄은 반드시 빈 줄로 둡니다.\n"
        "3. 세 번째 줄부터 본문을 작성하며, 핵심 변경 사항 불릿(`- `) 1~2개와 "
        "주요 변경 파일명 1~3개를 자연스럽게 포함합니다.\n"
        "4. 마크다운 코드 블록(```)이나 불필요한 인사말은 절대 출력하지 마세요."
    )

    files_preview = ", ".join(changed_files[:10]) if changed_files else "(없음)"
    user_prompt = (
        f"[현재 브랜치]\n{branch}\n\n"
        f"[변경된 파일 목록]\n{files_preview}\n\n"
        f"[git status --short]\n{status_short or '(없음)'}\n\n"
        f"[git diff]\n{diff_text or '(diff 내용 없음)'}\n\n"
        "위 변경 사항을 바탕으로 커밋 메시지 초안을 작성해 주세요."
    )

    return system_prompt, user_prompt


# [2구역] PR 초안 생성용 프롬프트 조립 함수
def build_pr_prompts(
    branch: str,
    status_short: str,
    diff_text: str,
    changed_files: list[str],
) -> tuple[str, str]:
    """
    PR 제목 및 본문 초안 생성용 (system_prompt, user_prompt) 튜플을 반환합니다.
    """
    system_prompt = (
        "당신은 코드 리뷰 문화가 잘 정착된 팀의 시니어 소프트웨어 엔지니어입니다.\n"
        "제공된 Git 변경 사항을 바탕으로 동료 리뷰어가 이해하기 쉬운 PR(Pull Request) 초안을 작성하세요.\n\n"
        "[필수 출력 형식 - 아래 구조를 정확히 지켜주세요]\n"
        "TITLE: <1줄 PR 제목, 최대 80자>\n\n"
        "## Why\n"
        "- 변경 배경 및 해결하려는 문제 (최소 1개 불릿)\n\n"
        "## What\n"
        "- 핵심 변경 사항 요약 및 주요 파일 언급 (최소 1개 불릿)\n\n"
        "## How to Test\n"
        "- 리뷰어가 변경 사항을 검증할 수 있는 구체적 방법 (최소 1개 불릿)\n\n"
        "[주의 사항]\n"
        "- 마크다운 코드 블록(```)으로 전체 응답을 감싸지 마세요.\n"
        "- 세 섹션(## Why, ## What, ## How to Test)과 각 섹션의 `- ` 불릿을 반드시 포함하세요."
    )

    files_preview = ", ".join(changed_files[:10]) if changed_files else "(없음)"
    user_prompt = (
        f"[현재 브랜치]\n{branch}\n\n"
        f"[변경된 파일 목록]\n{files_preview}\n\n"
        f"[git status --short]\n{status_short or '(없음)'}\n\n"
        f"[git diff]\n{diff_text or '(diff 내용 없음)'}\n\n"
        "위 변경 사항을 바탕으로 PR 제목과 본문 초안을 작성해 주세요."
    )

    return system_prompt, user_prompt
