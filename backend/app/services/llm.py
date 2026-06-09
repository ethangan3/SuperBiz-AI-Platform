from collections.abc import AsyncGenerator

from openai import AsyncOpenAI
from langchain_openai import ChatOpenAI

from backend.app.core.config import get_settings


class LLMService:
    def __init__(self) -> None:
        self._client: AsyncOpenAI | None = None
        self._client_key: tuple[str, str] | None = None

    def get_client(self) -> AsyncOpenAI:
        settings = get_settings()
        api_key = settings.llm_api_key or settings.dashscope_api_key

        if not api_key:
            raise ValueError("未配置 OpenAI-Compatible LLM API Key")

        client_key = (settings.llm_base_url, api_key)
        if self._client is None or self._client_key != client_key:
            self._client = AsyncOpenAI(
                api_key=api_key,
                base_url=settings.llm_base_url,
                timeout=settings.llm_timeout_seconds,
            )
            self._client_key = client_key

        return self._client

    async def stream_chat(
        self,
        *,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncGenerator[str, None]:
        settings = get_settings()
        client = self.get_client()
        stream = await client.chat.completions.create(
            model=model or settings.llm_model,
            messages=messages,
            temperature=settings.llm_temperature if temperature is None else temperature,
            max_tokens=max_tokens or settings.llm_max_tokens,
            stream=True,
        )

        async for chunk in stream:
            if not chunk.choices:
                continue
            content = chunk.choices[0].delta.content
            if content:
                yield content

    async def complete_chat(
        self,
        *,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        settings = get_settings()
        client = self.get_client()
        response = await client.chat.completions.create(
            model=model or settings.llm_model,
            messages=messages,
            temperature=settings.llm_temperature if temperature is None else temperature,
            max_tokens=max_tokens or settings.llm_max_tokens,
            stream=False,
        )
        if not response.choices:
            return ""
        return response.choices[0].message.content or ""

    def create_langchain_chat_model(
        self,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatOpenAI:
        settings = get_settings()
        api_key = settings.llm_api_key or settings.dashscope_api_key

        if not api_key:
            raise ValueError("未配置 OpenAI-Compatible LLM API Key")

        return ChatOpenAI(
            model=model or settings.llm_model,
            api_key=api_key,
            base_url=settings.llm_base_url,
            temperature=settings.llm_temperature if temperature is None else temperature,
            max_tokens=max_tokens or settings.llm_max_tokens,
            timeout=settings.llm_timeout_seconds,
            streaming=True,
        )


llm_service = LLMService()
