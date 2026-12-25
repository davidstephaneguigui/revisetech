"""Generate authoring documents with the AI provider and validate them."""
from django.core.exceptions import ValidationError

from ai_services.services import GenerationError, generate_json

from .importing import schema_path, validate_plan
from .prompts import prompt_text

GENERATION_KINDS = ("sequence", "sessions", "session_detail", "activity")
GENERATION_SCHEMAS = {
    "sequence": "sequence_full",
    "sessions": "sessions",
    "session_detail": "session_detail",
    "activity": "activity",
}
OUTPUT_ENCODING_NOTE = (
    "Le document fourni peut utiliser un autre encodage : rédige la réponse "
    "en UTF-8, accents compris."
)


def generation_instructions(kind, **context):
    """Return the system message: prompt, encoding note and schema."""
    schema = schema_path(GENERATION_SCHEMAS[kind]).read_text(encoding="utf-8")
    return (
        f"{prompt_text(kind, **context)}\n\n"
        f"{OUTPUT_ENCODING_NOTE}\n\n"
        "Réponds uniquement par un objet JSON conforme à ce schéma :\n"
        f"{schema}"
    )


def generate_document(kind, document, context="", service=None, **prompt_context):
    """Generate one authoring document and check it against its schema."""
    if kind not in GENERATION_KINDS:
        raise GenerationError("Ce type de document n’est pas pris en charge.")
    user = f"{context.strip()}\n\n{document}" if context.strip() else document
    data = generate_json(
        generation_instructions(kind, **prompt_context),
        user,
        service=service,
    )
    try:
        return validate_plan(GENERATION_SCHEMAS[kind], data)
    except ValidationError as error:
        raise GenerationError(error.messages[0]) from error