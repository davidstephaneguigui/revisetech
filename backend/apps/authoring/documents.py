"""Read the editable documents uploaded for AI generation."""
from pathlib import Path

from django.core.exceptions import ValidationError

ALLOWED_DOCUMENT_EXTENSIONS = (".tex", ".xml")
MAX_DOCUMENT_BYTES = 512 * 1024
FALLBACK_ENCODINGS = ("utf-8-sig", "cp1252", "latin-1")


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


def read_editable_document(upload):
    """Return the text of an uploaded editable document."""
    suffix = Path(upload.name).suffix.lower()
    if suffix not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise ValidationError(
            "Choisissez un document modifiable (.tex ou .xml). "
            "Les PDF ne sont pas acceptés."
        )
    if upload.size > MAX_DOCUMENT_BYTES:
        raise ValidationError(
            "Le document dépasse la taille maximale de 512 Ko."
        )
    raw = upload.read()
    if b"\x00" in raw and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ValidationError("Le document n’est pas un fichier texte.")
    text = decode_document(raw)
    if "\x00" in text:
        raise ValidationError("Le document n’est pas un fichier texte.")
    if not text.strip():
        raise ValidationError("Le document est vide.")
    return text