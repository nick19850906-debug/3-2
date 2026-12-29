r"""
scripts/evaluate-mission.py - 과제 3-2 필수 요구사항 자동 검증 스크립트

[실생활 비유]
- 이 스크립트는 제출 전 모든 항목이 빠짐없이 준비되었는지 체크하는 '사전 검수관'입니다.
- 파일 구조, 하드코딩된 API 키 여부, README 필수 항목, 단위 테스트 실행 결과를 한 번에 확인합니다.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parent.parent

REQUIRED_FILES = [
    "main.py",
    "git_utils.py",
    "sanitizer.py",
    "prompt_builder.py",
    "ai_client.py",
    "validator.py",
    "requirements.txt",
    "README.md",
]

REQUIRED_README_KEYWORDS = [
    "AI_API_KEY",
    "commit",
    "pr",
    "--temperature",
    "--max-tokens",
    "--safe-mode",
    "-- Commit Message ---",
    "-- PR Title ---",
    "-- PR Body ---",
    "변경 사항이 없습니다",
    "[MASKED]",
]


def check_required_files() -> tuple[bool, str]:
    missing = [name for name in REQUIRED_FILES if not (ROOT / name).exists()]
    if missing:
        return False, f"누락된 파일: {', '.join(missing)}"
    return True, f"필수 파일 {len(REQUIRED_FILES)}개 모두 존재"


def check_no_hardcoded_keys() -> tuple[bool, str]:
    key_pattern = re.compile(r"\b(sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{20,})\b")
    hits: list[str] = []
    for py_file in ROOT.glob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        if key_pattern.search(content):
            hits.append(py_file.name)
    if hits:
        return False, f"하드코딩된 API 키 패턴 발견: {', '.join(hits)}"
    return True, "소스 코드 내 하드코딩된 API 키 없음"


def check_readme_sections() -> tuple[bool, str]:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    missing = [kw for kw in REQUIRED_README_KEYWORDS if kw not in readme]
    if missing:
        return False, f"README.md 누락 항목: {', '.join(missing)}"
    return True, f"README.md 필수 항목 {len(REQUIRED_README_KEYWORDS)}개 모두 포함"


def check_unit_tests() -> tuple[bool, str]:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return False, f"단위 테스트 실패:\n{proc.stdout}\n{proc.stderr}"
    return True, "단위 테스트 전체 통과"


def main() -> int:
    checks = [
        ("1. 필수 파일 구조", check_required_files),
        ("2. API 키 하드코딩 금지", check_no_hardcoded_keys),
        ("3. README.md 필수 항목", check_readme_sections),
        ("4. 단위 테스트 실행", check_unit_tests),
    ]

    passed = 0
    for title, fn in checks:
        ok, detail = fn()
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {title} - {detail}")
        if ok:
            passed += 1

    print(f"\n총 결과: {passed}/{len(checks)} PASS")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
