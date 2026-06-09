from dataclasses import dataclass
from pathlib import Path

from langchain_core.documents import Document as LangChainDocument
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from backend.app.core.config import get_settings


@dataclass(frozen=True)
class TextChunk:
    content: str
    chunk_index: int
    metadata: dict


class DocumentSplitter:
    def __init__(self) -> None:
        settings = get_settings()
        self.chunk_size = settings.chunk_max_size
        self.chunk_overlap = settings.chunk_overlap
        self.markdown_splitter = MarkdownHeaderTextSplitter(
            headers_to_split_on=[
                ("#", "h1"),
                ("##", "h2"),
            ],
            strip_headers=False,
        )
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            length_function=len,
            is_separator_regex=False,
        )

    def split(
        self,
        content: str,
        *,
        file_path: str,
        file_type: str,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> list[TextChunk]:
        text_splitter = self._text_splitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        if file_type in {"md", "markdown"}:
            documents = self._split_markdown(content, text_splitter)
        else:
            documents = self._split_text(content, text_splitter)

        documents = self._merge_small_chunks(documents, max_size=chunk_size or self.chunk_size)
        file_name = Path(file_path).name

        chunks: list[TextChunk] = []
        for index, document in enumerate(documents):
            metadata = {
                **document.metadata,
                "source": file_path,
                "file_name": file_name,
                "file_type": file_type,
                "chunk_index": index,
            }
            chunks.append(
                TextChunk(
                    content=document.page_content.strip(),
                    chunk_index=index,
                    metadata=metadata,
                )
            )

        return [chunk for chunk in chunks if chunk.content]

    def _text_splitter(
        self,
        *,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> RecursiveCharacterTextSplitter:
        if chunk_size is None and chunk_overlap is None:
            return self.text_splitter
        return RecursiveCharacterTextSplitter(
            chunk_size=chunk_size or self.chunk_size,
            chunk_overlap=chunk_overlap if chunk_overlap is not None else self.chunk_overlap,
            length_function=len,
            is_separator_regex=False,
        )

    def _split_markdown(
        self,
        content: str,
        text_splitter: RecursiveCharacterTextSplitter,
    ) -> list[LangChainDocument]:
        markdown_documents = self.markdown_splitter.split_text(content)
        return text_splitter.split_documents(markdown_documents)

    def _split_text(
        self,
        content: str,
        text_splitter: RecursiveCharacterTextSplitter,
    ) -> list[LangChainDocument]:
        return text_splitter.create_documents([content])

    def _merge_small_chunks(
        self,
        documents: list[LangChainDocument],
        min_size: int = 300,
        max_size: int | None = None,
    ) -> list[LangChainDocument]:
        if not documents:
            return []

        merged_documents: list[LangChainDocument] = []
        current_document: LangChainDocument | None = None

        for document in documents:
            if current_document is None:
                current_document = document
                continue

            can_merge = (
                len(document.page_content) < min_size
                and len(current_document.page_content) + len(document.page_content) <= (max_size or self.chunk_size)
            )
            if can_merge:
                current_document.page_content += f"\n\n{document.page_content}"
                current_document.metadata = {
                    **document.metadata,
                    **current_document.metadata,
                }
            else:
                merged_documents.append(current_document)
                current_document = document

        if current_document is not None:
            merged_documents.append(current_document)

        return merged_documents


document_splitter = DocumentSplitter()
