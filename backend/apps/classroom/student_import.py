from openpyxl import load_workbook


def read_student_workbook(uploaded_file):
    """Read a student import workbook and return rows for the importer."""
    workbook = load_workbook(
        uploaded_file,
        read_only=True,
        data_only=True,
        keep_links=False,
    )
    try:
        sheet = workbook.worksheets[0]
        rows = sheet.iter_rows(max_col=4, values_only=True)
        headers = next(rows, ())
        normalized_headers = tuple(
            str(value or "").strip().casefold() for value in headers[:3]
        )
        email_header = (
            str(headers[3] or "").strip().casefold()
            if len(headers) > 3
            else ""
        )

        if (
            normalized_headers != ("identifiant", "prénom", "nom")
            or email_header not in ("e-mail", "email")
        ):
            raise ValueError(
                "Le fichier Excel doit contenir les colonnes "
                "Identifiant, Prénom, Nom et E-mail dans cet ordre."
            )

        students = []
        for identifier, first_name, last_name, email in rows:
            username = "" if identifier is None else str(identifier).strip()
            first_name = str(first_name or "").strip()
            last_name = str(last_name or "").strip()
            email = str(email or "").strip()

            if not (username or first_name or last_name or email):
                continue

            students.append({
                "username": username,
                "first_name": first_name,
                "last_name": last_name,
                "email": email,
            })

        return students
    finally:
        workbook.close()