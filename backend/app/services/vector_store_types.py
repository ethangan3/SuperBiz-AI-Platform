from dataclasses import dataclass


@dataclass(frozen=True)
class KnowledgeSearchResult:
    chunk_id: str
    document_id: str
    file_name: str
    content: str
    score: float
    metadata: dict
