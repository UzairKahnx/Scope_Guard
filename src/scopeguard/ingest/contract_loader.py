"""Contract loader adapter.

Supports .txt, .pdf (text extraction), and .docx. Warns when a PDF appears to
be scanned (no extractable text).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class ContractResult:
    text: str
    warnings: list[str]


def _read_txt(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _read_pdf(path: Path) -> tuple[str, list[str]]:
    warnings: list[str] = []
    text = ""
    try:
        import pdfplumber  # type: ignore

        parts: list[str] = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                parts.append(page.extract_text() or "")
        text = "\n".join(parts)
    except ImportError:  # pragma: no cover - optional dep path
        try:
            import PyPDF2  # type: ignore

            reader = PyPDF2.PdfReader(str(path))
            text = "\n".join((p.extract_text() or "") for p in reader.pages)
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "PDF support requires pdfplumber or PyPDF2. Install with "
                "`pip install pdfplumber`."
            ) from exc

    if not text or len(text.strip()) < 20:
        warnings.append(
            "This PDF appears to be an image (scanned) or contains no "
            "extractable text. Please upload a text-based PDF or paste the "
            "contract text instead."
        )
    return text, warnings


def _read_docx(path: Path) -> str:
    try:
        import docx  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "DOCX support requires python-docx. Install with "
            "`pip install python-docx`."
        ) from exc
    document = docx.Document(str(path))
    return "\n".join(p.text for p in document.paragraphs)


def load_contract(path: str | Path) -> ContractResult:
    """Load a contract file and return (text, warnings)."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Contract file not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".txt":
        text = _read_txt(path)
        return ContractResult(text=text, warnings=[])
    if suffix == ".pdf":
        text, warnings = _read_pdf(path)
        return ContractResult(text=text, warnings=warnings)
    if suffix == ".docx":
        text = _read_docx(path)
        return ContractResult(text=text, warnings=[])

    raise ValueError(
        f"Unsupported contract file type '{suffix}'. Use .txt, .pdf, or .docx."
    )


def load_contract_text(text: str) -> ContractResult:
    """Accept raw contract text (paste mode)."""
    warnings: list[str] = []
    if len(text.strip()) < 100:
        warnings.append(
            "The contract looks very short. Results may be unreliable."
        )
    return ContractResult(text=text, warnings=warnings)
