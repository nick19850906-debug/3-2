"""
validator.py - AI 응답 형식 검증·후처리 및 터미널 구분선 출력 모듈

[실생활 비유]
- 이 파일은 출판 전 최종 원고를 다듬는 '교정 편집자'입니다.
- AI가 가끔 제목을 너무 길게 쓰거나 PR 필수 섹션(`## Why`, `## What`, `## How to Test`)을
  빼먹더라도, 규칙에 맞게 길이를 자르고 누락된 불릿을 보정해 깔끔한 구분선과 함께 출력합니다.
"""

from __future__ import annotations

import re


# [1구역] 길이 및 필수 섹션 규칙 상수
COMMIT_TITLE_MAX_LEN = 72
PR_TITLE_MAX_LEN = 80
REQUIRED_PR_SECTIONS = ("Why", "What", "How to Test")


# [2구역] 공통 문자열 정리 도우미 함수
def _strip_code_fences(text: str) -> str:
    """AI 응답이 마크다운 코드 블록(```...```)으로 감싸져 있을 때 껍질을 벗깁니다."""
    cleaned = text.strip()
    fence_match = re.match(r"^```[a-zA-Z0-9_-]*\s*\n(.*?)\n```$", cleaned, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    return cleaned


def _truncate_line(text: str, max_len: int) -> str:
    """한 줄 제목이 최대 글자 수를 넘지 않도록 안전하게 자릅니다."""
    single_line = " ".join(text.strip().splitlines()).strip()
    if len(single_line) <= max_len:
        return single_line
    # 말줄임표(...) 포함 최대 길이를 정확히 맞춥니다.
    return single_line[: max_len - 3].rstrip() + "..."


def _clean_title_prefix(raw_title: str) -> str:
    """제목 앞에 붙은 불필요한 접두사(TITLE:, #, 따옴표 등)를 제거합니다."""
    title = re.sub(r"^(?:TITLE|제목)\s*[:：]\s*", "", raw_title.strip(), flags=re.IGNORECASE)
    title = title.lstrip("#").strip()
    return title.strip('"`\'')


# [3구역] 커밋 메시지 검증 및 후처리 함수
def validate_commit_message(raw_text: str, changed_files: list[str]) -> str:
    """
    AI가 생성한 커밋 메시지를 규칙에 맞게 검증·보정합니다.
    - 제목: 1줄 필수, 최대 72자
    - 본문: 변경 파일 1~3개 언급 또는 핵심 변경 사항 불릿(`- `) 1~2개 포함 보장
    """
    cleaned = _strip_code_fences(raw_text)
    lines = [line.rstrip() for line in cleaned.splitlines()]

    # 비어 있지 않은 첫 줄을 제목으로 추출
    title_index = next((idx for idx, line in enumerate(lines) if line.strip()), None)
    if title_index is None:
        title = "chore: 변경 사항 반영"
        body_lines: list[str] = []
    else:
        title = _clean_title_prefix(lines[title_index]) or "chore: 변경 사항 반영"
        body_lines = [line.strip() for line in lines[title_index + 1 :] if line.strip()]

    title = _truncate_line(title, COMMIT_TITLE_MAX_LEN)

    # 본문 불릿 정리 (번호나 '*' 불릿이 있으면 '- '로 통일)
    normalized_body: list[str] = []
    for line in body_lines:
        if re.match(r"^[-*•]\s+", line):
            normalized_body.append(re.sub(r"^[-*•]\s+", "- ", line))
        else:
            normalized_body.append(f"- {line}")

    # 본문이 비어 있으면 변경 파일 목록(최대 3개)을 자동 보강
    if not normalized_body:
        if changed_files:
            preview = ", ".join(changed_files[:3])
            normalized_body.append(f"- 주요 변경 파일: {preview}")
        else:
            normalized_body.append("- 작업 트리 변경 사항 반영")

    # 본문에 변경 파일명이 하나도 없고 변경 파일 정보가 있다면 파일 요약 불릿 1줄 보강
    body_joined = "\n".join(normalized_body)
    mentions_any_file = any(path in body_joined for path in changed_files[:3])
    if changed_files and not mentions_any_file and len(normalized_body) < 2:
        preview = ", ".join(changed_files[:3])
        normalized_body.append(f"- 변경 파일: {preview}")

    return f"{title}\n\n" + "\n".join(normalized_body)


def format_commit_output(commit_message: str) -> str:
    """커밋 메시지를 `-- Commit Message ---` 구분선으로 구획 정리합니다."""
    return f"-- Commit Message ---\n{commit_message}\n---------------------"


# [4구역] PR 초안 검증 및 후처리 함수
def validate_pr_draft(raw_text: str, changed_files: list[str]) -> tuple[str, str]:
    """
    AI가 생성한 PR 초안을 검증·보정하여 (pr_title, pr_body) 튜플로 반환합니다.
    - PR 제목: 1줄, 최대 80자
    - PR 본문: `## Why`, `## What`, `## How to Test` 섹션과 각 섹션 최소 1개 불릿(`- `) 필수 보장
    """
    cleaned = _strip_code_fences(raw_text)
    lines = cleaned.splitlines()

    # 1단계: PR 제목 추출
    pr_title = ""
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r"^(?:TITLE|PR\s*TITLE|제목)\s*[:：]", stripped, flags=re.IGNORECASE):
            pr_title = _clean_title_prefix(stripped)
            break
        if not stripped.startswith("##"):
            pr_title = _clean_title_prefix(stripped)
            break

    if not pr_title:
        fallback_target = changed_files[0] if changed_files else "변경 사항"
        pr_title = f"{fallback_target} 업데이트"

    pr_title = _truncate_line(pr_title, PR_TITLE_MAX_LEN)

    # 2단계: 섹션별 본문 파싱 (대소문자 무관하게 Why / What / How to Test 인식)
    sections: dict[str, list[str]] = {name: [] for name in REQUIRED_PR_SECTIONS}
    current_section: str | None = None

    header_map = {name.lower(): name for name in REQUIRED_PR_SECTIONS}

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        header_match = re.match(r"^#{1,6}\s*(.+?)\s*$", stripped)
        if header_match:
            header_key = header_match.group(1).strip().lower()
            current_section = header_map.get(header_key)
            continue

        if current_section is not None:
            # 불릿 형식을 '- '로 정규화
            if re.match(r"^[-*•]\s+", stripped):
                bullet = re.sub(r"^[-*•]\s+", "- ", stripped)
            elif re.match(r"^\d+\.\s+", stripped):
                bullet = re.sub(r"^\d+\.\s+", "- ", stripped)
            else:
                bullet = f"- {stripped}"
            sections[current_section].append(bullet)

    # 3단계: 누락된 섹션에 최소 1개 이상의 기본 불릿 보정
    files_preview = ", ".join(changed_files[:3]) if changed_files else "관련 파일"
    default_bullets = {
        "Why": "- 코드 품질 개선 및 기능 요구사항 반영을 위해 변경했습니다.",
        "What": f"- 주요 변경 파일({files_preview})의 로직을 수정했습니다.",
        "How to Test": "- 로컬 환경에서 변경된 기능을 실행하고 정상 동작을 확인합니다.",
    }

    body_parts: list[str] = []
    for section_name in REQUIRED_PR_SECTIONS:
        bullets = sections[section_name] or [default_bullets[section_name]]
        body_parts.append(f"## {section_name}\n" + "\n".join(bullets))

    pr_body = "\n\n".join(body_parts)
    return pr_title, pr_body


def format_pr_output(pr_title: str, pr_body: str) -> str:
    """PR 제목과 본문을 `-- PR Title ---`, `-- PR Body ---` 구분선으로 구획 정리합니다."""
    return (
        f"-- PR Title ---\n{pr_title}\n\n"
        f"-- PR Body ---\n{pr_body}\n"
        f"--------------"
    )
