"""Split Markdown policies by section, so every chunk has a citable heading."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    source: str
    title: str
    section: str
    content: str
    chunk_index: int

    @property
    def embedding_text(self) -> str:
        return f"{self.title}\n{self.section}\n{self.content}"


def _split_long(body: str, max_chars: int) -> list[str]:
    """Pack whole paragraphs into pieces of at most max_chars, repeating the lead-in paragraph."""
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    pieces: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if current and len(current) + len(paragraph) + 2 > max_chars:
            pieces.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        pieces.append(current)
    return pieces


def chunk_markdown(text: str, source: str, max_chars: int = 900) -> list[Chunk]:
    title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else source
    chunks: list[Chunk] = []
    # Text before the first "##" (title and demo disclaimer) is not policy content.
    for block in re.split(r"^##\s+", text, flags=re.MULTILINE)[1:]:
        heading, _, body = block.partition("\n")
        for index, piece in enumerate(_split_long(body, max_chars)):
            chunks.append(Chunk(source, title, heading.strip(), piece, index))
    return chunks
