from openpyxl import load_workbook


def read_student_workbook(uploaded_file):
    """Read a student import workbook and return rows in the CSV import format."""
    workbook = load_workbook(
        uploaded_file,
        read_only=True,
        data_only=True,
        keep_links=False,
    )
    try:
        sheet = workbook.worksheets[0]
        rows = sheet.iter_rows(max_col=3, values_only=True)
        headers = next(rows, ())
        normalized_headers = tuple(
            str(value or "").strip().casefold() for value in headers
        )

        if normalized_headers != ("identifiant", "prénom", "nom"):
            raise ValueError(
                "Le fichier Excel doit contenir les colonnes "
                "Identifiant, Prénom et Nom dans cet ordre."
            )

        students = []
        for identifier, first_name, last_name in rows:
            username = "" if identifier is None else str(identifier).strip()
            first_name = str(first_name or "").strip()
            last_name = str(last_name or "").strip()

            if not (username or first_name or last_name):
                continue

            students.append({
                "username": username,
                "first_name": first_name,
                "last_name": last_name,
            })

        return students
    finally:
        workbook.close()