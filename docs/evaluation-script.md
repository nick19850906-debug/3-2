# 과제 3-2 동료·퍼실리테이터 평가 발표 대본 및 평가지표 답변

## 1. 30초 프로젝트 소개
> "안녕하세요. 과제 3-2로 **AI 기반 Git 커밋 메시지 & PR 초안 자동 생성기 CLI**를 구현했습니다.
> 웹 UI 없이 터미널에서 `python main.py commit` 또는 `python main.py pr`만 실행하면,
> 현재 Git 저장소의 `status`와 `diff`를 수집해 외부 AI API를 딱 1회 호출하고,
> 길이 규칙과 필수 섹션을 검증·보정한 초안을 터미널에 출력합니다.
> 안전을 위해 `git push`나 원격 PR 생성은 하지 않고 초안 출력까지만 담당합니다."

---

## 2. 관심사 분리(6개 모듈) 설명
1. **`main.py` (지휘자)**: `argparse`로 `commit`, `pr` 서브커맨드와 `--model`, `--temperature`, `--max-tokens`, `--safe-mode` 옵션을 받아 전체 파이프라인을 순서대로 실행합니다.
2. **`git_utils.py` (현장 기록관)**: `subprocess`로 `git status --short`, `git diff --cached`, `git diff`, 현재 브랜치명을 수집합니다. Git 저장소가 아니거나 변경 사항이 없을 때 안전하게 예외·종료 처리합니다.
3. **`sanitizer.py` (보안 검문소)**: `--safe-mode` 옵션이 켜지면 정규표현식으로 API Key(`sk-...`, `AIza...` 등), 이메일, 전화번호를 `[MASKED]`로 가리고, diff를 최대 10개 파일·200줄로 잘라 과금과 정보 유출을 막습니다.
4. **`prompt_builder.py` (기획자)**: `commit`용과 `pr`용 시스템·유저 프롬프트를 분리해 작성합니다.
5. **`ai_client.py` (통신 담당자)**: `AI_API_KEY` 환경변수를 사전 검증하고, Python 표준 라이브러리 `urllib.request`로 코디세이 COPA 게이트웨이(`https://copa.codyssey.kr`)의 **Anthropic Messages API**(`claude-sonnet-4`, `/v1/messages`)와 **OpenAI 호환 API**(`/v1/chat/completions`)를 1회 실행당 1회만 호출합니다. 401 인증 오류, 429 한도 초과, 네트워크 장애를 각각 분기 처리합니다.
6. **`validator.py` (교정 편집자)**: 커밋 제목 72자, PR 제목 80자 제한을 강제하고, PR 본문에 `## Why`, `## What`, `## How to Test`와 각 섹션 최소 1개 불릿(`- `)이 누락되지 않도록 후처리한 뒤 구분선으로 출력합니다.

---

## 3. 평가 지표별 답변 (항목 1 ~ 항목 4)

### 항목 1. 핵심 기능 동작 · 예외 · 파라미터 · 출력 규칙 검증

#### 1-1. 프로젝트 루트에서 커밋 메시지 생성 명령 실행 시 커밋 메시지가 터미널에 출력되는가?
- **답변:** 네. 프로젝트 루트에서 `python main.py commit`(또는 `--safe-mode` 포함)을 실행하면 [`git_utils.py`](../git_utils.py)가 현재 Git 변경 사항을 수집하고, [`ai_client.py`](../ai_client.py)가 AI API를 1회 호출한 뒤, [`validator.py`](../validator.py)의 `format_commit_output()`이 `-- Commit Message ---` 구분선 형태로 커밋 메시지 초안을 터미널에 출력합니다. (로컬 출력 전용이며 `git commit`/`push`는 수행하지 않습니다.)
- **코드 근거:** [`main.py` L149–L185](../main.py#L149-L185) (`run_cli`의 `command == "commit"` 분기), [`validator.py` L94–L96](../validator.py#L94-L96)

#### 1-2. PR 생성 명령 실행 시 PR 제목과 본문 초안이 터미널에 출력되는가?
- **답변:** 네. `python main.py pr`(또는 `--safe-mode` 포함)을 실행하면 `build_pr_prompts()`로 PR 전용 프롬프트를 생성해 AI 응답을 받은 뒤, `validate_pr_draft()`와 `format_pr_output()`이 `-- PR Title ---` 구역과 `-- PR Body ---` 구역으로 구분해 터미널에 출력합니다.
- **코드·테스트 근거:** [`main.py` L180–L184](../main.py#L180-L184), [`validator.py` L171–L178](../validator.py#L171-L178), [`tests/test_generator.py` L261–L290](../tests/test_generator.py#L261-L290) (`test_cli_pr_end_to_end_with_mock_api` 통과)

#### 1-3. AI API Key가 설정되지 않은 상태에서 실행하면 오류 메시지가 출력되고 종료되는가?
- **답변:** 네. `AI_API_KEY` 환경변수가 비어 있거나 설정되지 않은 상태에서 실행하면, Git 수집이나 외부 API 호출로 넘어가기 전 **2단계 사전 검증**에서 즉시 차단됩니다. `stderr`에 `[ERROR] AI_API_KEY 환경변수가 설정되지 않았습니다.`와 설정 예시(`예) export AI_API_KEY="YOUR_KEY"`)를 출력하고 **API 호출 0회, 종료 코드 `1`**로 종료합니다.
- **코드·테스트 근거:** [`ai_client.py` L38–L60](../ai_client.py#L38-L60) (`get_validated_api_key`), [`main.py` L112–L116](../main.py#L112-L116), [`tests/test_generator.py` L232–L239](../tests/test_generator.py#L232-L239) (`test_cli_missing_api_key_exits_with_1` 통과)

#### 1-4. Git 변경 사항이 없는 상태에서 실행하면 "변경 사항이 없습니다"에 준하는 메시지가 출력되는가?
- **답변:** 네. `git status --short`와 `git diff` 결과가 모두 비어 `changes.has_changes`가 `False`이면, AI API를 호출하지 않고 `[INFO] 변경 사항이 없습니다. 커밋 메시지를 생성하지 않고 종료합니다.`를 출력한 뒤 **종료 코드 `0`**으로 정상 종료합니다.
- **코드·테스트 근거:** [`git_utils.py` L152–L162](../git_utils.py#L152-L162), [`main.py` L125–L127](../main.py#L125-L127), [`tests/test_generator.py` L241–L259](../tests/test_generator.py#L241-L259) (`test_cli_no_changes_exits_with_0_and_exact_info` 통과)

#### 1-5. 출력된 PR 본문에 Why/What/How to Test 구조가 포함되고, 각 섹션에 최소 1개 불릿이 포함되는가?
- **답변:** 네. **프롬프트 지시 + 후처리 보정**의 이중 구조로 항상 보장합니다.
  1. [`prompt_builder.py` L56–L70](../prompt_builder.py#L56-L70)의 `build_pr_prompts()`가 `## Why`, `## What`, `## How to Test` 3개 섹션과 각 섹션 최소 1개 `- ` 불릿 작성을 명시합니다.
  2. AI가 일부 섹션이나 불릿을 누락하더라도 [`validator.py` L126–L168](../validator.py#L126-L168)의 `validate_pr_draft()`가 `REQUIRED_PR_SECTIONS = ("Why", "What", "How to Test")`를 순회하며 누락 섹션에 기본 `- ` 불릿을 보강하고, `*`/`•`/`1.` 형태도 `- ` 불릿으로 통일합니다.
- **테스트 근거:** [`tests/test_generator.py` L81–L97](../tests/test_generator.py#L81-L97) (`test_pr_enforces_title_limit_and_required_sections` 통과)

#### 1-6. `temperature` 또는 `max-tokens` 값을 변경해 실행했을 때 출력 길이/디테일 차이가 재현되는가?
- **답변:** 네. CLI에서 전달한 `--temperature`, `--max-tokens` 값이 [`ai_client.py` L215–L265](../ai_client.py#L215-L265)의 실제 요청 JSON(`temperature`, `max_tokens`)에 그대로 반영되며, 실행 시 `[INFO] AI API 호출 시작 (provider=..., model=..., temperature=..., max_tokens=...)` 로그로 적용 값을 투명하게 확인할 수 있습니다.
  - 예: 같은 `git diff`에서 `--temperature 0.1 --max-tokens 150`으로 실행하면 보수적이고 짧은 요약이 나오고, `--temperature 0.9 --max-tokens 500`으로 실행하면 표현이 다양하고 디테일이 풍부한 초안이 생성되어 차이를 바로 재현할 수 있습니다.
- **코드 근거:** [`main.py` L43–L54](../main.py#L43-L54), [`ai_client.py` L168–L173](../ai_client.py#L168-L173)

#### 1-7. 커밋/PR 출력이 정의된 길이/형식 규칙(제목 길이, 섹션 구조, 불릿 조건)을 만족하는가?
- **답변:** 네. [`validator.py`](../validator.py)가 출력 직전에 모든 규칙을 검증·보정합니다.
  - **공통:** 마크다운 코드 펜스(`` ``` ``) 제거 및 불필요한 제목 접두사(`TITLE:`, `#`, 따옴표) 정리
  - **커밋 메시지:** 1줄 제목 최대 **72자**(`COMMIT_TITLE_MAX_LEN = 72`, 초과 시 `...` 절단) + 빈 줄 + `- ` 불릿 본문(누락 시 변경 파일 최대 3개 자동 보강) + `-- Commit Message ---` 구분선
  - **PR 초안:** 1줄 제목 최대 **80자**(`PR_TITLE_MAX_LEN = 80`, 초과 시 `...` 절단) + `## Why` / `## What` / `## How to Test` 3개 섹션 및 각 섹션 최소 1개 `- ` 불릿 + `-- PR Title ---` / `-- PR Body ---` 구분선
- **테스트 근거:** [`tests/test_generator.py` L67–L97](../tests/test_generator.py#L67-L97) (`test_commit_truncates_long_title_and_adds_body`, `test_pr_enforces_title_limit_and_required_sections` 통과)

---

### 항목 2. 아키텍처 · 설계 · 오류 처리

#### 2-1. Git 변경 사항 수집 로직과 AI API 호출 로직을 왜 분리했는지 설명할 수 있는가?
- **구조:** [`git_utils.py`](../git_utils.py)는 로컬 Git CLI(`git status --short`, `git diff --cached`, `git diff`, 브랜치명)만 수집해 `GitChanges` 객체로 반환하고, [`ai_client.py`](../ai_client.py)는 문자열 프롬프트만 받아 외부 AI REST API와 통신합니다.
- **분리 이유 3가지:**
  1. **변경 영향 격리(교체 용이성):** AI 제공자(Anthropic ↔ OpenAI ↔ Gemini)나 엔드포인트가 바뀌어도 Git 수집 코드는 수정할 필요가 없고, 반대로 diff 수집 범위를 바꿔도 API 클라이언트 코드는 영향을 받지 않습니다.
  2. **독립 테스트 가능:** `git_utils.py`는 API 키나 네트워크 없이 임시 Git 저장소만으로 검증할 수 있고, `ai_client.py`는 Git 저장소 없이 HTTP 응답 모킹만으로 401/429 오류와 1회 호출 가드를 테스트할 수 있습니다.
  3. **중간 파이프라인 개입 및 비용 절감:** 수집과 호출이 분리되어 있어야 그 사이에 [`sanitizer.py`](../sanitizer.py)(`--safe-mode` 마스킹·전송량 제한)와 [`prompt_builder.py`](../prompt_builder.py)를 끼워 넣을 수 있고, 변경 사항이 없을 때 API를 **0회 호출**하고 즉시 종료할 수 있습니다.

#### 2-2. 프롬프트 구성 로직과 출력 포맷팅(길이 규칙 포함) 로직을 어떻게 분리했고, 그 이유를 설명할 수 있는가?
- **분리 방식:**
  - **입력 측 — [`prompt_builder.py`](../prompt_builder.py):** `build_commit_prompts()`, `build_pr_prompts()`가 AI가 원하는 형식을 따르도록 **사전 유도**하는 시스템·유저 프롬프트를 생성합니다.
  - **출력 측 — [`validator.py`](../validator.py):** `validate_commit_message()`, `validate_pr_draft()`가 마크다운 코드 펜스(`` ``` ``) 제거, 제목 길이 제한(`COMMIT_TITLE_MAX_LEN=72`, `PR_TITLE_MAX_LEN=80`), 누락된 본문·PR 필수 섹션(`## Why`, `## What`, `## How to Test`)과 `- ` 불릿을 **결정론적으로 보정**하고, `format_commit_output()` / `format_pr_output()`이 터미널 구분선으로 출력 형식을 정리합니다.
- **분리 이유:**
  1. **LLM의 확률적 한계 보완:** 프롬프트로 아무리 엄격히 지시해도 LLM은 확률적으로 글자 수를 넘기거나 코드 블록을 감싸는 등 규칙을 어길 수 있습니다. "유도(프롬프트)"와 "보장(검증·후처리)"을 분리해야 어떤 모델을 쓰더라도 일관된 출력 규격을 유지할 수 있습니다.
  2. **유지보수 및 검증 용이:** 제목 최대 길이나 구분선 디자인 등 출력 규칙이 바뀌었을 때 프롬프트를 재튜닝하지 않고 `validator.py`의 상수·함수만 수정해 단위 테스트로 즉시 검증할 수 있습니다.

#### 2-3. API 파라미터를 CLI 옵션으로 설계한 이유(재현성/실험 용이성)를 설명할 수 있는가?
- **구현:** [`main.py`](../main.py)의 `build_parser()`에서 `--model`, `--temperature`(기본 `0.3`), `--max-tokens`(기본 `500`), `--safe-mode`를 `commit`/`pr` 공통 옵션으로 제공하고, 실행 로그에 실제 사용된 파라미터(`provider`, `model`, `temperature`, `max_tokens`)를 출력합니다.
- **설계 이유:**
  1. **실험 용이성:** 코드에 값을 하드코딩하면 매번 소스를 수정해야 하지만, CLI 옵션으로 열어두면 같은 `git diff`에 대해 `--temperature 0.1` vs `0.9`, `--model claude-sonnet-4` vs `gpt-4o-mini`처럼 **코드 수정 없이 명령어 한 줄로 A/B 비교 실험**이 가능합니다.
  2. **재현성(Reproducibility):** 동일한 저장소 상태에서 실행한 CLI 명령어와 `[INFO]` 로그의 파라미터 조합을 공유하면, 다른 팀원이나 평가자도 같은 조건으로 결과를 재현·검증할 수 있습니다.
  3. **상황별 유연성:** 평상시에는 안정적인 기본값으로 바로 쓰되, 대규모 PR처럼 긴 요약이 필요할 때만 `--max-tokens`를 늘리는 등 작업 크기에 맞게 유연하게 조절할 수 있습니다.

#### 2-4. 오류 처리(API Key 누락, 네트워크 오류 등)를 어떤 방식으로 구현했고, 왜 그렇게 했는지 설명할 수 있는가?
- **구현 방식 (사전 차단 Fail-Fast + 도메인 예외 + HTTP 상태 코드별 분기):**
  1. **API 호출 전 사전 검증 ([`main.py`](../main.py)):**
     - 옵션 범위 검증(`_validate_cli_options`: `temperature` `0.0~2.0`, `max-tokens >= 50`)
     - `AI_API_KEY` 누락 검증(`get_validated_api_key()` → `MissingApiKeyError`, 설정 예시 출력 후 `exit code 1`, **API 호출 0회**)
     - 비-Git 저장소(`GitRepositoryError`, `exit code 1`) 및 무변경(`exit code 0`, 정상 종료) 분기
  2. **API 통신 예외 세분화 ([`ai_client.py`](../ai_client.py) `_post_json`):**
     - `HTTPError` 상태 코드 분기: `401/403`(인증·권한 오류), `429`(요청 한도 초과), `400`(잘못된 모델/파라미터), `5xx`(서버 일시 장애) + 서버 에러 상세 메시지 안전 추출(`_extract_error_detail`).
     - `URLError`, `TimeoutError`, `socket.timeout`을 잡아 `30초` 타임아웃 및 네트워크 점검 안내.
     - `JSONDecodeError`, 예상 외 응답 구조, 빈 응답까지 `AIClientError`로 일원화.
  3. **표준 CLI 규약 준수:** 모든 오류는 Traceback 대신 `[ERROR]` 메시지로 `stderr`에 출력하고 종료 코드 `1`을 반환합니다.
- **그렇게 구현한 이유:**
  - **비용·시간 낭비 방지:** 키 누락·잘못된 옵션·무변경 상태에서 외부 API 호출 전에 미리 차단(Fail-Fast)해야 불필요한 네트워크 대기와 과금을 막을 수 있습니다.
  - **즉시 해결 가능한 안내:** 원시 스택 트레이스 대신 원인별 조치 방법(키 설정, 재시도, 옵션 확인)을 한국어로 안내하고, 종료 코드 `0`/`1`을 명확히 나눠 쉘 스크립트나 CI 연동에도 안전하게 동작하도록 했습니다.

---

### 항목 3. AI 파라미터 · 프롬프트 · 후처리 전략

#### 3-1. AI API 요청 시 `temperature` 값을 높이거나 낮추면 결과가 어떻게 달라지는지 설명할 수 있는가?
- **동작 원리:** 다음 토큰을 뽑을 때 확률 분포의 무작위성(창의성)을 조절하는 파라미터입니다.
- **낮출 때 (`0.0 ~ 0.3`, 기본값 `0.3`):** 확률이 가장 높은 표현을 우선 선택하므로 **결과가 일관되고 예측 가능하며, diff 사실에 충실하고 출력 규칙(72자·섹션 구조)을 잘 지킵니다.**
- **높일 때 (`0.7 ~ 1.0+`):** 덜 흔한 단어까지 선택해 표현이 다양·창의적으로 변하지만, 같은 diff에서도 결과가 매번 달라지고 **diff에 없는 내용을 추측(환각)하거나 형식 규칙을 벗어날 위험**이 커집니다.
- **구현 반영:** 커밋/PR 문서는 창의성보다 **정확성·일관성·규칙 준수**가 중요해 기본값을 `0.3`으로 두었고, Anthropic API는 최대 `1.0`까지만 허용하므로 `_call_anthropic_api()`에서 `1.0` 초과 시 자동으로 `1.0`으로 보정해 오류를 방지했습니다.

#### 3-2. `max_tokens` 값이 결과물에 어떤 영향을 미치며, 어떤 기준으로 값을 설정했는지 설명할 수 있는가?
- **결과물에 미치는 영향:** AI가 생성할 수 있는 **최대 출력 길이 상한**을 결정합니다.
  - 값이 **너무 작으면** PR 본문의 `## How to Test`나 문장 중간이 잘린 불완전한 초안이 나옵니다.
  - 값이 **너무 크면** 불필요하게 장황한 설명이 붙어 응답 시간이 길어지고 출력 토큰 비용이 늘어납니다.
- **설정 기준 (기본값 `500`, 최소 하한 `50`):**
  - **기본값 `500`:** 한국어는 글자당 토큰 소모가 영어보다 크므로, 커밋 메시지(제목 1줄 + 불릿 1~2개)와 PR 초안(제목 + `Why`/`What`/`How to Test` 3개 섹션)이 중간에 잘리지 않으면서도 간결하게 요약되도록 균형을 맞춘 기준입니다.
  - **최소 하한 `50` (`_validate_cli_options`):** 제목 1줄조차 완성 못 하는 값(`0`, 음수 등)으로 무의미한 API 호출을 하는 실수를 사전에 막기 위한 안전 기준입니다.

#### 3-3. 커밋/PR 용도에 맞는 결과를 얻기 위해 프롬프트에 어떤 정보를 포함했고, 왜 그렇게 구성했는지 설명할 수 있는가?
- **User Prompt에 포함한 4가지 Git 컨텍스트 ([`prompt_builder.py`](../prompt_builder.py)):**
  1. `[현재 브랜치]`: `feat/login`, `fix/auth` 같은 브랜치명에서 작업 목적(신규 기능·버그 수정 등)을 추론할 수 있게 합니다.
  2. `[변경된 파일 목록]` + `[git status --short]`: 추가(`A`)·수정(`M`)·삭제(`D`)·신규(`??`) 상태를 요약 제공해, `--safe-mode`로 diff가 200줄에서 잘리더라도 전체 변경 범위를 놓치지 않게 합니다.
  3. `[git diff]`: 실제 코드 변경의 구체적 근거를 제공합니다.
- **용도별 System Prompt 분리 구성:**
  - **커밋용 (`build_commit_prompts`):** `git log --oneline` 가독성이 핵심이므로 **1줄 제목(50자 권장, 72자 엄수, `feat: ...` 예시) + 빈 줄 + 핵심 변경 불릿 1~2개와 주요 파일명 1~3개**를 요구하고, 코드 블록과 인사말을 금지했습니다.
  - **PR용 (`build_pr_prompts`):** 동료 리뷰어의 의사결정이 목적이므로 `TITLE: <최대 80자>` 아래 **`## Why`(배경), `## What`(핵심 변경), `## How to Test`(검증 방법)** 3개 섹션과 각 섹션 최소 1개 `- ` 불릿을 명시해 리뷰에 꼭 필요한 정보만 구조화했습니다.

#### 3-4. 길이/형식 규칙을 "재생성"으로 해결할지 "후처리"로 해결할지 선택했다면, 그 선택 이유를 설명할 수 있는가?
- **선택:** [`validator.py`](../validator.py)의 **후처리(Post-processing)** 방식을 선택했습니다.
- **선택 이유 4가지:**
  1. **1회 호출 보장 및 비용·지연 방지:** 본 도구는 `AIClient.call_count` 가드로 **실행당 1회 호출**을 강제합니다. 재생성(Retry) 방식은 규칙 위반 시 API를 여러 번 호출해 비용과 대기 시간이 늘어나고, 다시 생성해도 또 어길 가능성이 남습니다.
  2. **100% 결정론적 규칙 보장:** 후처리는 코드로 검증·보정하므로 코드 펜스 제거, 커밋 72자/PR 80자 절단(`...`), 누락된 PR 섹션과 불릿 보완을 **항상 100% 보장**할 수 있습니다.
  3. **역할 시너지(유도 + 안전망):** 평소에는 프롬프트가 자연스러운 초안을 유도하고, LLM이 간혹 형식을 벗어날 때만 `validator.py`가 최소한의 안전망으로 교정합니다.
  4. **테스트 확정성:** 외부 API 없이도 초과 길이·누락 섹션 같은 예외 케이스를 [`tests/test_generator.py`](../tests/test_generator.py)에서 100% 재현·검증할 수 있습니다.

---

### 항목 4. 실무 안전성 · 보안 · 팀 적용 확장

#### 4-1. AI가 생성한 커밋/PR 텍스트를 바로 사용하지 않고 검토가 필요한 이유를 설명할 수 있는가?
1. **비즈니스 맥락(Why)의 한계:** `git diff`는 "무엇이(What)" 바뀌었는지는 보여주지만, "왜(Why)" 이 방식을 선택했는지(기획 변경, 장애 이슈 번호, 트레이드오프)는 코드 밖에 있어 AI가 피상적으로 쓰거나 오해할 수 있습니다.
2. **환각(Hallucination) 위험:** 특히 `## How to Test` 항목에서 실제로 실행하지 않은 테스트를 통과했다고 적거나, 의도와 다르게 기능을 과장·왜곡해 설명할 수 있습니다.
3. **잘린 diff로 인한 누락:** `--safe-mode`의 10개 파일·200줄 제한에 걸린 큰 변경에서는 뒤쪽의 중요한 수정(예: 설정 변경, Breaking Change)이 요약에서 빠질 수 있습니다.
4. **최종 책임은 개발자(Human-in-the-loop):** 커밋 히스토리와 PR은 팀의 공식 기록이므로, 본 도구도 의도적으로 `git commit`/`git push`/원격 PR 생성 기능을 배제하고 **로컬 초안 출력 전용**으로 설계해 개발자가 반드시 검토 후 반영하도록 했습니다.

#### 4-2. `git diff`에 민감정보(API Key, 개인정보 등)가 포함될 수 있는 상황과 이를 방지하기 위한 방안을 설명할 수 있는가?
- **포함될 수 있는 상황:**
  - 로컬 테스트 중 임시로 하드코딩한 API 키(`sk-...`, `AIza...`, `x-api-key`), AWS 키(`AKIA...`), GitHub 토큰(`ghp_...`), DB 비밀번호가 diff에 남아 있는 경우.
  - `.env` 설정 파일이 `.gitignore`에 누락되어 변경 목록에 잡히거나, 테스트 샘플 데이터·로그에 실제 사용자의 이메일·전화번호·Bearer 토큰이 섞여 있는 경우.
  - 이 diff가 외부 AI API로 그대로 전송되면 외부 서버 로그 등에 민감정보가 유출될 수 있습니다.
- **방지 방안:**
  1. **도구 내 전처리 ([`sanitizer.py`](../sanitizer.py) `--safe-mode`):** API 전송 전 정규표현식으로 주요 키·토큰·`password=`·이메일·전화번호를 `[MASKED]`로 치환하고, diff를 최대 10개 파일·200줄로 제한합니다. 또한 도구 자체의 키도 하드코딩하지 않고 환경변수 `AI_API_KEY`로만 읽습니다.
  2. **팀 환경 다층 방어:** `.gitignore`로 `.env`/인증서 추적 차단, `gitleaks`·`detect-secrets` 같은 pre-commit 훅으로 커밋 전 자동 탐지, 민감 파일(`.env*`, `*.pem`)은 diff 수집 대상에서 원천 제외하는 방식을 함께 적용합니다.

#### 4-3. 이 도구를 실제 팀 프로젝트에 적용한다면 어떤 기능을 가장 먼저 추가하거나 개선하고 싶은지, 그 우선순위 근거를 설명할 수 있는가?
1. **1순위 — `--safe-mode` 기본 활성화(Opt-out) + 민감·자동생성 파일 제외 + `--staged-only` 옵션**
   - *근거(보안·정확도·비용 최우선):* 팀 실무에서는 단 한 번의 시크릿 유출도 치명적이므로 마스킹을 선택이 아닌 **기본값(Secure by Default)**으로 전환해야 합니다. 동시에 `.env`, `package-lock.json` 같은 노이즈 파일을 제외하고 스테이징된 변경만 선택(`--staged-only`)하면 초안 품질이 올라가고 토큰 비용도 줄어듭니다.
2. **2순위 — 팀 컨벤션/PR 템플릿 자동 연동 (`.git-ai.json`, `.github/pull_request_template.md`)**
   - *근거(팀 표준화):* 팀마다 커밋 접두사 규칙(Conventional Commits, 이슈 번호 필수 여부, 언어)과 PR 템플릿이 다릅니다. 저장소 설정과 기존 PR 템플릿을 자동으로 읽어 프롬프트·검증기에 반영하면 팀원 누구나 별도 교육 없이 팀 규칙에 맞는 초안을 얻을 수 있습니다.
3. **3순위 — 검토를 유지한 워크플로 연동 (클립보드 복사 / `git commit -e` 또는 `gh pr create --draft` 선택 실행)**
   - *근거(생산성과 안전성 균형):* 초안을 터미널에서 매번 복사·붙여넣기하는 번거로움을 줄이되, 자동 `push`가 아닌 편집기나 Draft PR로 연결해 **사람의 최종 검토 단계를 유지하면서** 실무 활용도를 높일 수 있습니다.

---

## 4. 평가장 라이브 시연 순서 (Windows CMD)

```cmd
:: 1단계: 프로젝트 루트로 이동 (필수)
cd C:\Users\domod\3-2-ai-git-generator

:: [지표 1-3] API Key 미설정 시 오류 출력 및 종료(EXIT_CODE=1) 확인
set AI_API_KEY=
python main.py commit
echo EXIT_CODE=%ERRORLEVEL%

:: [지표 1-4] 키 설정 후, 변경 사항 없을 때 안내 메시지 및 정상 종료(EXIT_CODE=0) 확인
set AI_API_KEY=발급받은_virtual_key
python main.py commit
echo EXIT_CODE=%ERRORLEVEL%

:: 시연용 임시 변경 파일 생성 (테스트 후 삭제)
echo # demo change > demo_eval_temp.py

:: [지표 1-1, 1-7] 커밋 메시지 출력 및 72자·불릿 형식 확인
python main.py commit --safe-mode

:: [지표 1-2, 1-5, 1-7] PR 제목·본문(Why/What/How to Test + 각 불릿) 확인
python main.py pr --safe-mode

:: [지표 1-6] temperature / max-tokens 변화에 따른 출력 길이·디테일 차이 비교
python main.py pr --temperature 0.1 --max-tokens 150 --safe-mode
python main.py pr --temperature 0.9 --max-tokens 500 --safe-mode

:: 시연용 임시 파일 정리 (워킹 트리 원복)
del demo_eval_temp.py
```

---

## 5. 추가 예상 질문 & 답변
- **Q1. 왜 `requests`나 공식 SDK 대신 `urllib.request`를 썼나요?**
  - A. Python 3.10+ 표준 라이브러리만으로 코디세이 COPA의 Anthropic Messages API(`claude-sonnet-4`, `x-api-key`, `anthropic-version: 2023-06-01`, `content` 블록 응답)와 OpenAI 호환 API를 모두 깔끔하게 호출할 수 있어서, 외부 패키지 의존성 충돌 없이 어느 환경에서나 즉시 실행되도록 설계했습니다.
- **Q2. AI가 형식을 어기면 어떻게 되나요?**
  - A. `validator.py`가 마크다운 코드 블록 껍질을 제거하고, 제목 길이를 72자/80자 이하로 자르며, 누락된 PR 섹션이나 불릿을 자동으로 보정해 항상 일관된 형식을 보장합니다.
- **Q3. 민감정보 유출과 API 과금은 어떻게 막았나요?**
  - A. API 키는 `AI_API_KEY` 환경변수에서만 읽고 코드에 하드코딩하지 않았습니다. 또한 `--safe-mode`로 diff 내 키·이메일·전화번호를 `[MASKED]` 처리하고 10파일/200줄로 제한하며, `AIClient.call_count`로 1회 실행당 1회 호출만 허용합니다.
