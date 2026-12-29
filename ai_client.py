"""
ai_client.py - 외부 AI API 인증 검증, 1회 호출 및 예외 처리 모듈

[실생활 비유]
- 이 파일은 외부 AI 서버와 직접 통화하는 '전담 통신 담당자'입니다.
- 통화를 걸기 전에 신분증(`AI_API_KEY`)이 있는지 먼저 검사하고,
  실행 1회당 딱 1번만 API를 호출하며, 인증 실패(401)·한도 초과(429)·네트워크 장애를
  사람이 이해하기 쉬운 한국어 안내 문구로 바꿔 알려줍니다.

[기술 특징]
- 별도 외부 라이브러리 없이 Python 기본 표준 라이브러리(`urllib.request`, `json`)만 사용해
  추가 설치 오류 없이 즉시 실행됩니다.
- OpenAI 호환 Chat Completions API(기본값: `gpt-4o-mini`)와
  Google Gemini REST API(`gemini-*` 모델 또는 `AIza...` 키 자동 인식)를 모두 지원합니다.
"""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request


# [1구역] 기본 설정 상수
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_TIMEOUT_SECONDS = 30

MISSING_API_KEY_MESSAGE = (
    "[ERROR] AI_API_KEY 환경변수가 설정되지 않았습니다.\n"
    '예) export AI_API_KEY="YOUR_KEY"'
)


# [2구역] 사용자 정의 예외 클래스
class MissingApiKeyError(RuntimeError):
    """AI_API_KEY 환경변수가 비어 있거나 설정되지 않았을 때 발생하는 예외."""


class AIClientError(RuntimeError):
    """AI API 호출 중 네트워크, 인증(401), 한도 초과(429), 응답 파싱 오류가 발생했을 때의 예외."""


# [3구역] AI_API_KEY 사전 검증 함수
def get_validated_api_key() -> str:
    """
    환경변수 `AI_API_KEY`를 읽어 유효성을 사전 검증합니다.
    (보안을 위해 키는 절대 코드에 하드코딩하지 않습니다.)
    """
    api_key = os.environ.get("AI_API_KEY", "").strip()
    if not api_key:
        raise MissingApiKeyError(MISSING_API_KEY_MESSAGE)
    return api_key


# [4구역] 사용할 모델 및 API 제공자 자동 결정 함수
def resolve_model_name(requested_model: str | None, api_key: str) -> str:
    """
    사용자가 `--model`을 지정하면 그대로 사용하고,
    지정하지 않았을 때는 키 접두사(`AIza...`)를 보고 Gemini/OpenAI 기본 모델을 자동 선택합니다.
    """
    if requested_model and requested_model.strip():
        return requested_model.strip()
    if api_key.startswith("AIza"):
        return DEFAULT_GEMINI_MODEL
    return DEFAULT_OPENAI_MODEL


# [5구역] AI API 클라이언트 클래스 (1회 실행당 최대 1회 호출 보장)
class AIClient:
    """외부 AI REST API를 1회 호출하고 응답 텍스트를 반환하는 클라이언트."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.api_key = api_key if api_key is not None else get_validated_api_key()
        self.base_url = (
            base_url
            or os.environ.get("AI_API_BASE_URL", "").strip()
            or DEFAULT_OPENAI_BASE_URL
        )
        self.timeout = timeout
        self.call_count = 0  # 이번 실행에서 AI API를 몇 번 호출했는지 기록

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 500,
    ) -> str:
        """
        시스템·유저 프롬프트를 전달해 AI 응답 텍스트를 받아옵니다.
        비용 보호를 위해 1회 실행당 1회만 호출하도록 제한합니다.
        """
        if self.call_count >= 1:
            raise AIClientError(
                "비용 보호 정책에 따라 1회 실행당 AI API는 최대 1회만 호출할 수 있습니다."
            )

        resolved_model = resolve_model_name(model, self.api_key)
        use_gemini = (
            resolved_model.lower().startswith("gemini")
            and self.base_url == DEFAULT_OPENAI_BASE_URL
        )

        print(
            f"[INFO] AI API 호출 시작 "
            f"(model={resolved_model}, temperature={temperature}, max_tokens={max_tokens})"
        )

        self.call_count += 1

        if use_gemini:
            text = self._call_gemini_api(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=resolved_model,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        else:
            text = self._call_openai_compatible_api(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=resolved_model,
                temperature=temperature,
                max_tokens=max_tokens,
            )

        print(f"[INFO] AI API 호출 완료 (이번 실행 누적 호출 횟수: {self.call_count}회)")
        return text

    # [5-1] OpenAI 호환 Chat Completions REST API 호출
    def _call_openai_compatible_api(
        self,
        system_prompt: str,
        user_prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        payload = {
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        data = self._post_json(self.base_url, payload, headers)

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIClientError(
                "AI API 응답 형식이 예상과 다릅니다. 모델명 또는 엔드포인트 설정을 확인해 주세요."
            ) from exc

        if not isinstance(content, str) or not content.strip():
            raise AIClientError("AI API가 빈 응답을 반환했습니다.")
        return content.strip()

    # [5-2] Google Gemini generateContent REST API 호출
    def _call_gemini_api(
        self,
        system_prompt: str,
        user_prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        encoded_model = urllib.parse.quote(model, safe="")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{encoded_model}:generateContent"
        )
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        data = self._post_json(url, payload, headers)

        try:
            parts = data["candidates"][0]["content"]["parts"]
            content = "".join(part.get("text", "") for part in parts)
        except (KeyError, IndexError, TypeError) as exc:
            raise AIClientError(
                "Gemini API 응답 형식이 예상과 다릅니다. 모델명 또는 안전 필터 상태를 확인해 주세요."
            ) from exc

        if not content.strip():
            raise AIClientError("Gemini API가 빈 응답을 반환했습니다.")
        return content.strip()

    # [5-3] HTTP POST 요청 및 상태 코드별 예외 분기 처리
    def _post_json(
        self,
        url: str,
        payload: dict[str, object],
        headers: dict[str, str],
    ) -> dict[str, object]:
        body_bytes = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url=url,
            data=body_bytes,
            headers=headers,
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw_body = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            status = exc.code
            error_detail = self._extract_error_detail(exc)

            if status in (401, 403):
                raise AIClientError(
                    f"AI API 인증에 실패했습니다 (HTTP {status}). "
                    f"AI_API_KEY가 올바른지, 만료되거나 권한이 부족하지 않은지 확인해 주세요. "
                    f"{error_detail}"
                ) from exc
            if status == 429:
                raise AIClientError(
                    f"AI API 요청 한도를 초과했습니다 (HTTP 429). "
                    f"잠시 후 다시 시도하거나 API 요금제/사용량 한도를 확인해 주세요. "
                    f"{error_detail}"
                ) from exc
            if status == 400:
                raise AIClientError(
                    f"잘못된 API 요청입니다 (HTTP 400). "
                    f"--model, --temperature, --max-tokens 옵션 값을 확인해 주세요. "
                    f"{error_detail}"
                ) from exc
            if status >= 500:
                raise AIClientError(
                    f"AI 서버에 일시적인 장애가 발생했습니다 (HTTP {status}). "
                    f"잠시 후 다시 시도해 주세요. {error_detail}"
                ) from exc
            raise AIClientError(
                f"AI API 요청이 실패했습니다 (HTTP {status}). {error_detail}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            raise AIClientError(
                f"네트워크 연결 실패 또는 응답 시간 초과({self.timeout}초)가 발생했습니다. "
                f"인터넷 연결 상태를 확인한 뒤 다시 시도해 주세요. (원인: {exc})"
            ) from exc

        try:
            parsed = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise AIClientError("AI API 응답을 JSON으로 해석하는 데 실패했습니다.") from exc

        if not isinstance(parsed, dict):
            raise AIClientError("AI API 응답이 올바른 JSON 객체 형태가 아닙니다.")
        return parsed

    @staticmethod
    def _extract_error_detail(exc: urllib.error.HTTPError) -> str:
        """HTTP 오류 응답 본문에서 핵심 에러 메시지만 안전하게 뽑아냅니다."""
        try:
            raw = exc.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
                msg = parsed["error"].get("message")
                if msg:
                    return f"(상세: {msg})"
        except Exception:
            pass
        return ""
