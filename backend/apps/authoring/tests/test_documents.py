"""Designer workshop: sequences, sessions, quizzes, activity proposals."""

import zipfile
from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from apps.authoring.documents import (
    MAX_DECOMPRESSED_DOCUMENT_BYTES,
    read_editable_document,
)


class EditableDocumentTests(SimpleTestCase):
    def test_a_tex_document_is_read_as_text(self):
        upload = SimpleUploadedFile(
            "cours.tex", "\\section{Binaire}\n0 et 1".encode("utf-8")
        )
        self.assertEqual(
            read_editable_document(upload), "\\section{Binaire}\n0 et 1"
        )

    def test_an_xml_document_is_read_as_text(self):
        upload = SimpleUploadedFile(
            "cours.xml", "<cours>Binaire</cours>".encode("utf-8")
        )
        self.assertEqual(read_editable_document(upload), "<cours>Binaire</cours>")

    def test_a_windows_encoded_document_is_read_without_refusal(self):
        upload = SimpleUploadedFile(
            "cours.tex", "L’été en binaire".encode("cp1252")
        )
        self.assertEqual(read_editable_document(upload), "L’été en binaire")

    def test_a_utf16_document_with_bom_is_read_as_text(self):
        upload = SimpleUploadedFile("cours.tex", "Binaire".encode("utf-16"))
        self.assertEqual(read_editable_document(upload), "Binaire")

    def test_a_pdf_document_is_refused(self):
        upload = SimpleUploadedFile(
            "cours.pdf", b"%PDF-1.4", content_type="application/pdf"
        )
        with self.assertRaisesMessage(
            ValidationError, "Les PDF ne sont pas acceptés"
        ):
            read_editable_document(upload)

    def test_an_oversized_document_is_refused(self):
        upload = SimpleUploadedFile("cours.tex", b"a" * (512 * 1024 + 1))
        with self.assertRaisesMessage(ValidationError, "taille maximale"):
            read_editable_document(upload)

    def test_a_binary_document_is_refused(self):
        upload = SimpleUploadedFile("cours.tex", b"\x00\x01\x02")
        with self.assertRaisesMessage(ValidationError, "fichier texte"):
            read_editable_document(upload)

    def test_an_empty_document_is_refused(self):
        upload = SimpleUploadedFile("cours.tex", b"   \n")
        with self.assertRaisesMessage(ValidationError, "vide"):
            read_editable_document(upload)

    def test_a_docx_document_is_read_as_text(self):
        document = _office_zip({
            "word/document.xml": (
                '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                'wordprocessingml/2006/main"><w:body>'
                "<w:p><w:r><w:t>Binaire</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>0 et 1</w:t></w:r></w:p>"
                "</w:body></w:document>"
            )
        })
        upload = SimpleUploadedFile("cours.docx", document)
        self.assertEqual(read_editable_document(upload), "Binaire\n0 et 1")

    def test_a_pptx_document_is_read_as_text_by_slide(self):
        document = _office_zip({
            "ppt/slides/slide1.xml": (
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/'
                'presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/'
                'drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody>'
                "<a:p><a:r><a:t>Le binaire</a:t></a:r></a:p>"
                "<a:p><a:r><a:t>0 et 1</a:t></a:r></a:p>"
                "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
            ),
            "ppt/slides/slide2.xml": (
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/'
                'presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/'
                'drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody>'
                "<a:p><a:r><a:t>Exercices</a:t></a:r></a:p>"
                "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
            ),
        })
        upload = SimpleUploadedFile("cours.pptx", document)
        self.assertEqual(
            read_editable_document(upload),
            "Diapositive 1\nLe binaire\n0 et 1"
            "\n\nDiapositive 2\nExercices",
        )

    def test_a_broken_office_document_is_refused(self):
        upload = SimpleUploadedFile("cours.docx", b"pas une archive")
        with self.assertRaisesMessage(ValidationError, "Word"):
            read_editable_document(upload)

    def test_an_office_archive_that_expands_too_much_is_refused(self):
        document = _office_zip({
            "word/document.xml": " " * (MAX_DECOMPRESSED_DOCUMENT_BYTES + 1),
        })
        upload = SimpleUploadedFile("cours.docx", document)
        with self.assertRaisesMessage(ValidationError, "décompressé"):
            read_editable_document(upload)


def _office_zip(members):
    """Build a minimal Office archive for document reader tests."""
    buffer = BytesIO()
    with zipfile.ZipFile(
        buffer, "w", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return buffer.getvalue()

