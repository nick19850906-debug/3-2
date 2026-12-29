"""
git_utils.py - Git 저장소 상태와 변경 사항(diff)을 수집하는 모듈

[실생활 비유]
- 이 파일은 코드 변경 내역을 조사하는 '현장 기록관'입니다.
- 터미널에서 직접 `git status`, `git diff`를 쳐서 눈으로 확인하는 대신,
  Python의 `subprocess` 모듈로 Git 명령어를 실행해 결과를 깔끔하게 모아옵니다.
"""

from __future__ import annotations

from dataclasses import dataclass
import subprocess


# [1구역] 사용자 정의 예외 클래스
# - Git 저장소가 아니거나 Git 실행에 실패했을 때, 원인을 명확히 구분하기 위해 만듭니다.
class GitRepositoryError(RuntimeError):
    """현재 폴더가 Git 저장소가 아니거나 Git 명령어 실행에 실패했을 때 발생하는 예외."""


# [2구역] 수집 결과를 담는 데이터 상자 (dataclass)
# - 브랜치명, 상태 요약, 변경 파일 목록, 전체 diff 텍스트를 하나의 객체로 묶어 전달합니다.
@dataclass
class GitChanges:
    branch: str
    status_short: str
    changed_files: list[str]
    diff_text: str
    has_changes: bool


# [3구역] Git 명령어 공통 실행 도우미 함수
def _run_git_command(args: list[str], cwd: str | None = None) -> subprocess.CompletedProcess[str]:
    """
    Git 명령어를 안전하게 실행하고 결과를 반환합니다.

    - capture_output=True: 터미널에 바로 출력하지 않고 결과 문자열을 변수로 받습니다.
    - text=True, encoding="utf-8", errors="replace":
      Windows 환경(cp949)에서 한글 파일명이나 한글 주석 때문에 깨지는 오류를 방지합니다.
    """
    try:
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise GitRepositoryError(
            "시스템에 'git'이 설치되어 있지 않거나 PATH에 등록되지 않았습니다."
        ) from exc


# [4구역] Git 저장소 여부 및 현재 브랜치 확인 함수
def ensure_git_repository(cwd: str | None = None) -> None:
    """현재 작업 디렉터리가 유효한 Git 저장소인지 확인합니다."""
    result = _run_git_command(["rev-parse", "--is-inside-work-tree"], cwd=cwd)
    if result.returncode != 0 or result.stdout.strip().lower() != "true":
        raise GitRepositoryError(
            "현재 폴더는 Git 저장소가 아닙니다. Git 프로젝트 폴더로 이동한 뒤 다시 실행해 주세요."
        )


def get_current_branch(cwd: str | None = None) -> str:
    """
    현재 체크아웃된 Git 브랜치 이름을 반환합니다.
    (커밋이 아직 1개도 없는 초기 저장소일 경우에도 에러 없이 브랜치명을 가져옵니다.)
    """
    # 1순위: git branch --show-current (초기 저장소에서도 동작)
    result = _run_git_command(["branch", "--show-current"], cwd=cwd)
    branch = result.stdout.strip()
    if result.returncode == 0 and branch:
        return branch

    # 2순위: detached HEAD 등 특수 상황 대응
    fallback = _run_git_command(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd)
    if fallback.returncode == 0 and fallback.stdout.strip():
        return fallback.stdout.strip()

    return "HEAD"


# [5구역] git status --short 출력에서 파일 경로 목록 추출
def _parse_changed_files(status_short: str) -> list[str]:
    """
    `git status --short` 출력에서 변경된 파일명만 깔끔하게 뽑아냅니다.
    예) ' M main.py' -> 'main.py', 'R  old.py -> new.py' -> 'new.py'
    """
    files: list[str] = []
    for raw_line in status_short.splitlines():
        if not raw_line.strip():
            continue
        # 앞의 2글자는 상태 코드(예: ' M', 'A ', '??'), 3번째 글자는 공백입니다.
        path_part = raw_line[3:].strip() if len(raw_line) > 3 else raw_line.strip()
        # 파일 이름 변경(Rename)인 경우 'old -> new'에서 새 파일명을 취합니다.
        if " -> " in path_part:
            path_part = path_part.split(" -> ")[-1].strip()
        # 공백 포함 경로에 붙은 따옴표 제거
        path_part = path_part.strip('"')
        if path_part and path_part not in files:
            files.append(path_part)
    return files


# [6구역] 핵심 진입 함수: 현재 저장소의 모든 변경 사항 수집
def collect_git_changes(cwd: str | None = None) -> GitChanges:
    """
    현재 Git 저장소의 브랜치명, `git status --short`, staged/unstaged `git diff`를 수집합니다.

    [동작 순서]
    1. Git 저장소가 맞는지 확인
    2. 현재 브랜치명 조회
    3. `git status --short`로 변경 파일 목록 파악
    4. `git diff --cached`(스테이징된 변경) + `git diff`(작업 트리 변경) 수집
    5. 변경 사항이 전혀 없으면 has_changes=False 반환
    """
    ensure_git_repository(cwd=cwd)

    branch = get_current_branch(cwd=cwd)
    status_proc = _run_git_command(["status", "--short"], cwd=cwd)
    if status_proc.returncode != 0:
        raise GitRepositoryError(
            f"git status 실행 중 오류가 발생했습니다: {status_proc.stderr.strip()}"
        )

    status_short = status_proc.stdout.strip()
    changed_files = _parse_changed_files(status_short)

    # staged(--cached) 변경 사항과 unstaged 변경 사항을 모두 수집합니다.
    staged_diff = _run_git_command(["diff", "--cached"], cwd=cwd).stdout.strip()
    unstaged_diff = _run_git_command(["diff"], cwd=cwd).stdout.strip()

    diff_sections: list[str] = []
    if staged_diff:
        diff_sections.append(staged_diff)
    if unstaged_diff:
        diff_sections.append(unstaged_diff)

    # 새로 만든 파일(Untracked, '??')만 있는 경우에도 AI가 변경 내용을 알 수 있게 요약 추가
    untracked_files = [
        line[3:].strip().strip('"')
        for line in status_short.splitlines()
        if line.startswith("?? ")
    ]
    if untracked_files and not diff_sections:
        untracked_summary = "\n".join(f"+ [신규 파일 추가] {path}" for path in untracked_files)
        diff_sections.append(untracked_summary)

    combined_diff = "\n\n".join(diff_sections).strip()
    has_changes = bool(status_short or combined_diff)

    return GitChanges(
        branch=branch,
        status_short=status_short,
        changed_files=changed_files,
        diff_text=combined_diff,
        has_changes=has_changes,
    )
