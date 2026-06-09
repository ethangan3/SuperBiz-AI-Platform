import hashlib
import math
import re

from openai import OpenAI

from backend.app.core.config import get_settings
from backend.app.core.exceptions import AppException


TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")


class EmbeddingService:
    def __init__(self) -> None:
        self._dashscope_client: OpenAI | None = None
        self._dashscope_api_key: str | None = None

    def embed_text(self, text: str) -> list[float]:
        embeddings = self.embed_texts([text])
        return embeddings[0] if embeddings else []

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        settings = get_settings()

        if not texts:
            return []

        if settings.embedding_provider == "dashscope":
            return self._embed_batch_with_dashscope(texts)

        return [self._embed_locally(text, settings.embedding_dimension) for text in texts]

    def _embed_batch_with_dashscope(self, texts: list[str]) -> list[list[float]]:
        settings = get_settings()

        if not settings.dashscope_api_key:
            raise AppException("未配置 DashScope API Key", code=500301, status_code=500)

        client = self._get_dashscope_client(settings.dashscope_api_key)
        embeddings: list[list[float]] = []

        for batch in chunked(texts, settings.embedding_batch_size):
            response = client.embeddings.create(
                model=settings.dashscope_embedding_model,
                input=batch,
                dimensions=settings.embedding_dimension,
                encoding_format="float",
            )
            embeddings.extend(list(item.embedding) for item in response.data)

        return embeddings

    def _get_dashscope_client(self, api_key: str) -> OpenAI:
        if self._dashscope_client is None or self._dashscope_api_key != api_key:
            self._dashscope_client = OpenAI(
                api_key=api_key,
                base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            )
            self._dashscope_api_key = api_key

        return self._dashscope_client

    def _embed_locally(self, text: str, dimension: int) -> list[float]:
        vector = [0.0] * dimension
        tokens = TOKEN_PATTERN.findall(text.lower())

        if not tokens:
            return vector

        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % dimension
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector

        return [value / norm for value in vector]


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0

    return sum(left_value * right_value for left_value, right_value in zip(left, right, strict=True))


def chunked(items: list[str], batch_size: int) -> list[list[str]]:
    safe_batch_size = max(batch_size, 1)
    return [items[index : index + safe_batch_size] for index in range(0, len(items), safe_batch_size)]


embedding_service = EmbeddingService()
