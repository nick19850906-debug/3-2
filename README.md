# 🤖 AI 기반 Git 커밋 메시지 & PR 초안 자동 생성기 (과제 3-2)

현재 Git 저장소의 변경 사항(`git status --short`, staged/unstaged `git diff`, 현재 브랜치명)을 수집해 외부 AI API를 **딱 1회 호출**하고,  
규칙에 맞게 검증·보정된 **커밋 메시지** 또는 **PR 제목·본문 초안**을 터미널에 출력하는 Python 3.10+ CLI 도구입니다.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![stdlib only](https://img.shields.io/badge/dependencies-stdlib%20only-success)
![evaluate](https://img.shields.io/badge/evaluate--mission-4%2F4%20PASS-brightgreen)
![tests](https://img.shields.io/badge/unittest-16%20passed-brightgreen)

> **안전 범위 안내**: 본 도구는 로컬 **초안 출력 전용**입니다. `git commit`, `git push`, GitHub PR 생성 API 등 원격 저장소 자동 반영 기능은 수행하지 않습니다.

---

## 🧭 동작 흐름 (Architecture)

```mermaid
flowchart LR
    A["CLI 실행 (main.py)"] --> B["API Key 검증 (ai_client.py)"]
    B --> C["Git 변경 수집 (git_utils.py)"]
    C --> D["--safe-mode 정제 (sanitizer.py)"]
    D --> E["프롬프트 생성 (prompt_builder.py)"]
    E --> F["AI API 1회 호출 (ai_client.py)"]
    F --> G["검증·후처리 및 출력 (validator.py)"]
```

---

## 🚀 설치 및 실행 방법

### 1) 저장소 클론 및 환경 준비
- **사전 요구사항**: Python `3.10` 이상 (`python --version`), Git 설치 (`git --version`)

```cmd
:: GitHub에서 클론할 경우
git clone https://github.com/nick19850906-debug/3-2.git
cd 3-2

:: 로컬 작업 폴더에서 실행할 경우 (Windows CMD)
cd C:\Users\domod\3-2-ai-git-generator

:: 의존성 안내 확인 (표준 라이브러리 전용이라 추가 설치 없이 통과)
pip install -r requirements.txt
```

### 2) 환경변수 `AI_API_KEY` 설정
API 키는 보안을 위해 코드에 하드코딩하지 않고 환경변수 `AI_API_KEY`로만 읽습니다.

| 환경 | 설정 명령어 |
| :--- | :--- |
| **Windows CMD** | `set AI_API_KEY=YOUR_KEY` |
| **Windows PowerShell** | `$env:AI_API_KEY="YOUR_KEY"` |
| **macOS / Linux (`bash`, `zsh`)** | `export AI_API_KEY="YOUR_KEY"` |

> **지원 API 안내 (코디세이 COPA 게이트웨이 기본 연동)**
> - 기본 Base URL은 `https://copa.codyssey.kr`이며, 기본 규격은 **Anthropic Messages API**(`POST /v1/messages`, 기본 모델 `claude-sonnet-4`, `x-api-key` + `anthropic-version: 2023-06-01`)입니다.
> - `--model gpt-4o-mini`처럼 OpenAI 호환 모델을 지정하면 `https://copa.codyssey.kr/v1/chat/completions` 경로로 자동 전환됩니다.
> - `AIza...` 키 + `gemini-*` 모델 사용 시 Google Gemini REST API로 연동되며, `AI_API_BASE_URL` / `AI_API_MODEL` 환경변수로 기본 엔드포인트와 모델을 바꿀 수 있습니다.

---

## ⚙️ 사용법 및 옵션

### 기본 실행 (`commit` / `pr`)
```cmd
python main.py commit
python main.py pr
```

### 옵션 조합 예시
```cmd
:: 민감정보 마스킹 + 보수적인 커밋 메시지
python main.py commit --safe-mode --temperature 0.2 --max-tokens 300

:: PR 초안 생성 (모델·온도·토큰 직접 지정)
python main.py pr --model claude-sonnet-4 --temperature 0.7 --max-tokens 600 --safe-mode

:: OpenAI 호환 모델로 전환해서 실행
python main.py commit --model gpt-4o-mini --safe-mode

:: 파라미터 비교 테스트
python main.py commit --temperature 0.1 --max-tokens 200 --safe-mode
python main.py commit --temperature 0.9 --max-tokens 500 --safe-mode
```

### CLI 옵션 요약

| 옵션 | 기본값 | 허용 범위 / 동작 | 설명 |
| :--- | :--- | :--- | :--- |
| `--model` | `claude-sonnet-4` (`AIza` 키: `gemini-2.0-flash`) | 모델명 문자열 | 호출할 AI 모델 지정 (예: `claude-sonnet-4`, `gpt-4o-mini`) |
| `--temperature` | `0.3` | `0.0` ~ `2.0` | 응답 창의성 조절 (낮을수록 일관적) |
| `--max-tokens` | `500` | 최소 `50` 이상 | AI 응답 최대 토큰 수 제한 |
| `--safe-mode` | `False` | 플래그 (`store_true`) | 민감정보 `[MASKED]` 치환 + diff 10개 파일 / 200줄 제한 |

---

## 🧱 폴더 및 모듈 구조 (관심사 분리)

```text
3-2/
├── main.py                  # CLI 진입점 (argparse 서브커맨드 및 전체 파이프라인)
├── git_utils.py             # subprocess 기반 git status / diff / 브랜치 수집
├── sanitizer.py             # --safe-mode 민감정보 마스킹 및 diff 전송량 제한
├── prompt_builder.py        # commit / pr 전용 시스템·유저 프롬프트 생성
├── ai_client.py             # AI_API_KEY 검증, 1회 호출 보장, 401/429/네트워크 예외 분기
├── validator.py             # 출력 길이·필수 섹션/불릿 후처리 및 구분선 출력
├── requirements.txt         # 의존성 안내 (Python 3.10+ 표준 라이브러리 전용)
├── README.md                # 프로젝트 가이드 및 출력 예시
├── tests/
│   └── test_generator.py    # 핵심 모듈 및 CLI 흐름 단위 테스트 (16개)
├── scripts/
│   └── evaluate-mission.py  # 과제 3-2 요구사항 자동 점검 스크립트
└── docs/
    └── evaluation-script.md # 동료·퍼실리테이터 평가용 발표 대본
```

| 파일 | 역할 요약 |
| :--- | :--- |
| `main.py` | `commit`, `pr` 서브커맨드와 공통 옵션 파싱, 모듈 간 흐름 조율 |
| `git_utils.py` | `git status --short`, `git diff --cached`, `git diff`, 브랜치명 수집 및 예외 처리 |
| `sanitizer.py` | API 키·이메일·전화번호 정규식 마스킹 + 최대 10개 파일 / 200줄 전송 제한 |
| `prompt_builder.py` | 커밋(72자 이내) 및 PR(`## Why`, `## What`, `## How to Test`) 프롬프트 분리 |
| `ai_client.py` | `urllib.request` 기반 외부 API 1회 호출, `call_count` 보호, HTTP 상태 코드별 오류 안내 |
| `validator.py` | 코드 펜스 제거, 제목 길이 보정(커밋 72자/PR 80자), 누락 섹션·불릿 보정 및 출력 포맷팅 |

---

## 💻 실제 터미널 출력 예시

### 1) 커밋 메시지 생성 성공 (`python main.py commit --safe-mode`)
```text
[INFO] --safe-mode 적용: 민감정보 1건 마스킹, 파일 2/2개, 줄 48/48줄 전송
[INFO] AI API 호출 시작 (provider=anthropic, model=claude-sonnet-4, temperature=0.3, max_tokens=500)
[INFO] AI API 호출 완료 (이번 실행 누적 호출 횟수: 1회)

-- Commit Message ---
feat: 사용자 입력 검증 및 민감정보 마스킹 로직 추가

- sanitizer.py에 API 키·이메일·전화번호 정규식 마스킹 규칙 구현
- main.py에 --safe-mode 옵션 연동 및 전송량 요약 로그 출력 추가
---------------------
```

### 2) PR 초안 생성 성공 (`python main.py pr`)
```text
[INFO] AI API 호출 시작 (provider=anthropic, model=claude-sonnet-4, temperature=0.3, max_tokens=500)
[INFO] AI API 호출 완료 (이번 실행 누적 호출 횟수: 1회)

-- PR Title ---
feat: CLI 기반 AI 커밋 메시지 및 PR 초안 생성기 구현

-- PR Body ---
## Why
- 반복적인 커밋 메시지 및 PR 본문 작성 시간을 줄이고 팀 컨벤션을 일관되게 유지하기 위해 구현했습니다.

## What
- git_utils.py, sanitizer.py, prompt_builder.py, ai_client.py, validator.py, main.py로 관심사를 분리해 CLI 도구를 구성했습니다.
- 커밋 제목(최대 72자), PR 제목(최대 80자) 및 필수 섹션(`## Why`, `## What`, `## How to Test`) 자동 보정 로직을 추가했습니다.

## How to Test
- `python -m unittest discover -s tests -v`로 단위 테스트 전체 통과 여부를 확인합니다.
- `python main.py commit --safe-mode` 및 `python main.py pr` 실행 후 구분선 출력 형식을 확인합니다.
--------------
```

### 3) 변경 사항 없음 (exit code `0`, API 호출 0회)
```text
[INFO] 변경 사항이 없습니다. 커밋 메시지를 생성하지 않고 종료합니다.
```

### 4) 에러 처리 (`AI_API_KEY` 누락 · HTTP 401 · HTTP 429)
```text
[ERROR] AI_API_KEY 환경변수가 설정되지 않았습니다.
예) export AI_API_KEY="YOUR_KEY"
```
*(exit code `1`로 즉시 종료, API 호출 0회)*

```text
[ERROR] AI API 인증에 실패했습니다 (HTTP 401). AI_API_KEY가 올바른지, 만료되거나 권한이 부족하지 않은지 확인해 주세요.
```

```text
[ERROR] AI API 요청 한도를 초과했습니다 (HTTP 429). 잠시 후 다시 시도하거나 API 요금제/사용량 한도를 확인해 주세요.
```

---

## 🛡️ 보안 정책 (`--safe-mode`) 및 API 비용 안내

개발 중 임시로 작성한 시크릿이 `git diff`에 섞여 외부 AI 서버로 전송되는 사고를 방지하기 위해 `--safe-mode` 옵션을 제공합니다.

### 민감정보 마스킹 대상 및 전송량 제한

| 구분 | 탐지 패턴 / 기준 | 처리 방식 |
| :--- | :--- | :--- |
| **OpenAI API Key** | `sk-...`, `sk-proj-...` | `[MASKED]` |
| **Google / Gemini Key** | `AIza...` | `[MASKED]` |
| **GitHub / AWS / Slack 토큰** | `ghp_...` 등, `AKIA...`, `xox[baprs]-...` | `[MASKED]` |
| **Bearer / 일반 시크릿** | `Bearer ...`, `x-api-key: ...`, `api_key=...`, `password=...` | `[MASKED]` |
| **이메일 / 전화번호** | `user@domain.com`, `010-1234-5678` 등 | `[MASKED]` |
| **diff 전송량 제한** | 최대 **10개 파일** / 최대 **200줄** | 초과분 절단 + `[SAFE-MODE TRUNCATED]` 안내 |

### API 비용 및 요청 횟수 보호
- **1회 실행당 1회 호출 강제**: `AIClient.call_count` 가드로 중복 호출을 원천 차단하고, 실행 로그에 누적 호출 횟수를 출력합니다.
- **무변경 / 키 누락 시 0회 호출**: `AI_API_KEY`가 없거나 변경 사항이 없으면 외부 API를 호출하지 않고 종료합니다.
- **원격 자동 반영 배제**: `git push`, GitHub PR 생성 API 연동 없이 안전한 초안 출력까지만 수행합니다.

---

## 🧪 검증 및 테스트 (Windows CMD)

```cmd
cd C:\Users\domod\3-2-ai-git-generator
```

| 검증 항목 | 명령어 | 기대 결과 |
| :--- | :--- | :--- |
| ✅ 과제 자동 점검 | `python scripts\evaluate-mission.py` | `총 결과: 4/4 PASS` |
| 🧪 단위 테스트 | `python -m unittest discover -s tests -v` | `Ran 16 tests ... OK` |
| 🔑 API Key 누락 | `set AI_API_KEY=` 후 `python main.py commit` | `[ERROR]` 안내 및 `EXIT_CODE=1` |
| 📝 커밋 초안 생성 | `python main.py commit --safe-mode` | `-- Commit Message ---` 구분선 출력 |
| 🔀 PR 초안 생성 | `python main.py pr --safe-mode` | `-- PR Title ---`, `-- PR Body ---` 출력 |
