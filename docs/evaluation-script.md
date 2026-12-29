# 과제 3-2 동료·퍼실리테이터 평가 발표 대본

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

## 3. 예상 질문 & 답변
- **Q1. 왜 `requests`나 공식 SDK 대신 `urllib.request`를 썼나요?**
  - A. Python 3.10+ 표준 라이브러리만으로 코디세이 COPA의 Anthropic Messages API(`claude-sonnet-4`, `x-api-key`, `anthropic-version: 2023-06-01`, `content` 블록 응답)와 OpenAI 호환 API를 모두 깔끔하게 호출할 수 있어서, 외부 패키지 의존성 충돌 없이 어느 환경에서나 즉시 실행되도록 설계했습니다.
- **Q2. AI가 형식을 어기면 어떻게 되나요?**
  - A. `validator.py`가 마크다운 코드 블록 껍질을 제거하고, 제목 길이를 72자/80자 이하로 자르며, 누락된 PR 섹션이나 불릿을 자동으로 보정해 항상 일관된 형식을 보장합니다.
- **Q3. 민감정보 유출과 API 과금은 어떻게 막았나요?**
  - A. API 키는 `AI_API_KEY` 환경변수에서만 읽고 코드에 하드코딩하지 않았습니다. 또한 `--safe-mode`로 diff 내 키·이메일·전화번호를 `[MASKED]` 처리하고 10파일/200줄로 제한하며, `AIClient.call_count`로 1회 실행당 1회 호출만 허용합니다.
