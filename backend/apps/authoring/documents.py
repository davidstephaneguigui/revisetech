"""Read the editable documents uploaded for AI generation."""
import re
import zipfile
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree

from django.core.exceptions import ValidationError

ALLOWED_DOCUMENT_EXTENSIONS = (".docx", ".pptx", ".tex", ".xml")
MAX_DOCUMENT_BYTES = 512 * 1024
MAX_DECOMPRESSED_DOCUMENT_BYTES = 5 * 1024 * 1024
FALLBACK_ENCODINGS = ("utf-8-sig", "cp1252", "latin-1")
WORD_NAMESPACE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DRAWING_NAMESPACE = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
SLIDE_NAME = re.compile(r"ppt/slides/slide(\d+)\.xml")

OFFICE_ERRORS = (
    zipfile.BadZipFile,
    KeyError,
    OSError,
    ElementTree.ParseError,
    RuntimeError,
)


def decode_document(raw):
    """Decode an uploaded text file without blocking on its encoding."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for encoding in FALLBACK_ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _paragraphs(root, namespace):
    """Return the non-empty text of each paragraph in an Office XML tree."""
    parts = []
    for paragraph in root.iter(f"{namespace}p"):
        text = "".join(
            node.text or "" for node in paragraph.iter(f"{namespace}t")
        ).strip()
        if text:
            parts.append(text)
    return parts


def _check_archive_size(archive):
    """Refuse an Office archive whose decompressed content is too large."""
    total_size = sum(info.file_size for info in archive.infolist())
    if total_size > MAX_DECOMPRESSED_DOCUMENT_BYTES:
        raise ValidationError(
            "Le document est trop volumineux une fois décompressé."
        )


def _read_word(raw):
    """Return the text of a Word document."""
    try:
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            _check_archive_size(archive)
            root = ElementTree.fromstring(archive.read("word/document.xml"))
    except OFFICE_ERRORS as error:
        raise ValidationError("Le document Word n’est pas lisible.") from error
    return "\n".join(_paragraphs(root, WORD_NAMESPACE))


def _read_slides(raw):
    """Return the text of a PowerPoint presentation, slide by slide."""
    try:
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            slides = []
            for name in archive.namelist():
                match = SLIDE_NAME.fullmatch(name)
                if match:
                    slides.append((int(match.group(1)), name))
            slides.sort()
            if not slides:
                raise ValidationError(
                    "Le document PowerPoint n’est pas lisible."
                )
            blocks = []
            for number, name in slides:
                root = ElementTree.fromstring(archive.read(name))
                parts = _paragraphs(root, DRAWING_NAMESPACE)
                if parts:
                    blocks.append(
                        f"Diapositive {number}\n" + "\n".join(parts)
                    )
    except OFFICE_ERRORS as error:
        raise ValidationError(
            "Le document PowerPoint n’est pas lisible."
        ) from error
    return "\n\n".join(blocks)


def read_editable_document(upload):
    """Return the text of an uploaded editable document."""
    suffix = Path(upload.name).suffix.lower()
    if suffix not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise ValidationError(
            "Choisissez un document modifiable (.docx, .pptx, .tex ou .xml). "
            "Les PDF ne sont pas acceptés."
        )
    if upload.size > MAX_DOCUMENT_BYTES:
        raise ValidationError(
            "Le document dépasse la taille maximale de 512 Ko."
        )
    raw = upload.read()
    if suffix == ".docx":
        text = _read_word(raw)
    elif suffix == ".pptx":
        text = _read_slides(raw)
    else:
        if b"\x00" in raw and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            raise ValidationError("Le document n’est pas un fichier texte.")
        text = decode_document(raw)
        if "\x00" in text:
            raise ValidationError("Le document n’est pas un fichier texte.")
    if not text.strip():
        raise ValidationError("Le document est vide.")
    return text