import csv
import re
from io import StringIO

import aiofiles


async def parse_text_file(file_path: str) -> str:
    file_type = file_path.rsplit(".", 1)[-1].lower() if "." in file_path else "txt"
    if file_type == "pdf":
        return clean_text(parse_pdf_file(file_path))
    if file_type == "docx":
        return clean_text(parse_docx_file(file_path))
    if file_type in {"html", "htm"}:
        return clean_text(await parse_html_file(file_path))
    if file_type == "csv":
        return clean_text(await parse_csv_file(file_path))
    content = await read_text_with_fallback(file_path)
    return clean_text(content)


async def read_text_with_fallback(file_path: str) -> str:
    encodings = ("utf-8-sig", "utf-8", "gb18030")
    last_error: UnicodeDecodeError | None = None

    for encoding in encodings:
        try:
            async with aiofiles.open(file_path, encoding=encoding) as file:
                return await file.read()
        except UnicodeDecodeError as exc:
            last_error = exc

    if last_error is not None:
        raise last_error

    return ""


def clean_text(content: str) -> str:
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    content = re.sub(r"[ \t]+\n", "\n", content)
    content = re.sub(r"\n{4,}", "\n\n\n", content)
    return content.strip()


def parse_pdf_file(file_path: str) -> str:
    from pypdf import PdfReader

    reader = PdfReader(file_path)
    pages: list[str] = []
    for index, page in enumerate(reader.pages, 1):
        page_text = page.extract_text() or ""
        if page_text.strip():
            pages.append(f"[[page:{index}]]\n{page_text}")
    return "\n\n".join(pages)


def parse_docx_file(file_path: str) -> str:
    from docx import Document as DocxDocument

    document = DocxDocument(file_path)
    parts: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            parts.append(text)

    for table_index, table in enumerate(document.tables, 1):
        rows: list[str] = []
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            rows.append(" | ".join(cell for cell in cells if cell))
        if rows:
            parts.append(f"[[table:{table_index}]]\n" + "\n".join(rows))

    return "\n\n".join(parts)


async def parse_html_file(file_path: str) -> str:
    from bs4 import BeautifulSoup

    content = await read_text_with_fallback(file_path)
    soup = BeautifulSoup(content, "lxml")
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer"]):
        tag.decompose()
    return soup.get_text("\n")


async def parse_csv_file(file_path: str) -> str:
    content = await read_text_with_fallback(file_path)
    reader = csv.DictReader(StringIO(content))
    if reader.fieldnames:
        lines: list[str] = []
        for row_number, row in enumerate(reader, 1):
            fields = [f"{key}: {value}" for key, value in row.items() if value not in (None, "")]
            if fields:
                lines.append(f"[[row:{row_number}]] " + "; ".join(fields))
        return "\n".join(lines)

    fallback_reader = csv.reader(StringIO(content))
    return "\n".join(
        f"[[row:{row_number}]] " + " | ".join(cell for cell in row if cell)
        for row_number, row in enumerate(fallback_reader, 1)
    )
