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
- 기본 게이트웨이는 코디세이 COPA API(`https://copa.codyssey.kr`)이며,
  1) Anthropic Messages API (`POST /v1/messages`, 기본 모델: `claude-sonnet-4`)
  2) OpenAI 호환 Chat Completions API (`POST /v1/chat/completions`, 예: `gpt-4o-mini`)
  3) Google Gemini REST API (`AIza...` 키 + `gemini-*` 모델 사용 시)
  를 모두 지원합니다.
"""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request


# [1구역] 기본 설정 상수
DEFAULT_API_BASE_URL = "https://copa.codyssey.kr"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"
ANTHROPIC_VERSION = "2023-06-01"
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


# [4구역] 모델명, API 규격(provider), 엔드포인트 URL 결정 함수
def resolve_model_name(requested_model: str | None, api_key: str) -> str:
    """
    사용할 AI 모델명을 우선순위에 따라 결정합니다.
    1) CLI `--model` 인자
    2) 환경변수 `AI_API_MODEL`
    3) `AIza...` 키 접두사 -> Gemini 기본 모델
    4) 기본값 -> `claude-sonnet-4` (COPA Anthropic Messages API)
    """
    if requested_model and requested_model.strip():
        return requested_model.strip()

    env_model = os.environ.get("AI_API_MODEL", "").strip()
    if env_model:
        return env_model

    if api_key.startswith("AIza"):
        return DEFAULT_GEMINI_MODEL
    return DEFAULT_ANTHROPIC_MODEL


def resolve_provider(model: str, base_url: str, api_key: str) -> str:
    """
    모델명과 Base URL, 키 접두사를 보고 어떤 API 규격으로 요청할지 결정합니다.
    반환값: "anthropic" | "gemini" | "openai"
    """
    normalized_model = model.lower()
    normalized_base = base_url.rstrip("/")

    if normalized_model.startswith("claude") or normalized_base.endswith("/messages"):
        return "anthropic"
    if (
        normalized_model.startswith("gemini")
        and api_key.startswith("AIza")
        and normalized_base == DEFAULT_API_BASE_URL
    ):
        return "gemini"
    return "openai"


def resolve_endpoint_url(base_url: str, provider: str) -> str:
    """
    Base URL이 `https://copa.codyssey.kr`이든 `https://copa.codyssey.kr/v1`이든
    provider에 맞는 정확한 요청 경로를 자동으로 조합해 반환합니다.
    """
    base = base_url.rstrip("/")

    if provider == "anthropic":
        if base.endswith("/messages"):
            return base
        if base.endswith("/v1"):
            return f"{base}/messages"
        return f"{base}/v1/messages"

    if provider == "openai":
        if base.endswith("/chat/completions"):
            return base
        if base.endswith("/v1"):
            return f"{base}/chat/completions"
        return f"{base}/v1/chat/completions"

    return base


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
            or DEFAULT_API_BASE_URL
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
        provider = resolve_provider(resolved_model, self.base_url, self.api_key)

        print(
            f"[INFO] AI API 호출 시작 "
            f"(provider={provider}, model={resolved_model}, "
            f"temperature={temperature}, max_tokens={max_tokens})"
        )

        self.call_count += 1

        if provider == "anthropic":
            text = self._call_anthropic_api(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=resolved_model,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        elif provider == "gemini":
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

    # [5-1] Anthropic Messages REST API 호출 (COPA 기본 규격: /v1/messages)
    def _call_anthropic_api(
        self,
        system_prompt: str,
        user_prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        url = resolve_endpoint_url(self.base_url, "anthropic")

        # Anthropic API는 temperature가 0.0~1.0 범위이므로 초과 시 안전하게 보정합니다.
        effective_temperature = temperature
        if temperature > 1.0:
            print("[INFO] Anthropic 모델은 temperature 최대 1.0까지 지원하여 1.0으로 보정합니다.")
            effective_temperature = 1.0

        # Anthropic 규격: system은 최상위 필드, max_tokens 필수
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": effective_temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        data = self._post_json(url, payload, headers)

        # Anthropic 응답은 choices가 아니라 content 블록 배열로 내려옵니다.
        content_blocks = data.get("content")
        if not isinstance(content_blocks, list):
            raise AIClientError(
                "Anthropic API 응답 형식이 예상과 다릅니다. 모델명 또는 엔드포인트 설정을 확인해 주세요."
            )

        texts = [
            block["text"]
            for block in content_blocks
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ]
        content = "".join(texts).strip()
        if not content:
            raise AIClientError("Anthropic API가 빈 응답을 반환했습니다.")
        return content

    # [5-2] OpenAI 호환 Chat Completions REST API 호출 (/v1/chat/completions)
    def _call_openai_compatible_api(
        self,
        system_prompt: str,
        user_prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        url = resolve_endpoint_url(self.base_url, "openai")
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
        data = self._post_json(url, payload, headers)

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIClientError(
                "AI API 응답 형식이 예상과 다릅니다. 모델명 또는 엔드포인트 설정을 확인해 주세요."
            ) from exc

        if not isinstance(content, str) or not content.strip():
            raise AIClientError("AI API가 빈 응답을 반환했습니다.")
        return content.strip()

    # [5-3] Google Gemini generateContent REST API 호출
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

    # [5-4] HTTP POST 요청 및 상태 코드별 예외 분기 처리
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
