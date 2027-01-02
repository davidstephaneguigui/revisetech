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
        raw_headers = tuple(next(rows, ()))
        headers = [
            str(value or "").strip().casefold()
            for value in raw_headers[:4]
        ]
        headers += [""] * (4 - len(headers))

        new_format = (
            headers[0] == "prénom"
            and headers[1] == "nom"
            and headers[2] in ("e-mail", "email")
            and headers[3] == ""
        )
        old_format = (
            headers[0] == "identifiant"
            and headers[1] == "prénom"
            and headers[2] == "nom"
            and headers[3] in ("e-mail", "email")
        )
        if not (new_format or old_format):
            raise ValueError(
                "Le fichier Excel doit contenir les colonnes "
                "Prénom, Nom et E-mail dans cet ordre."
            )

        students = []
        for row in rows:
            row = tuple(row) + (None,) * (4 - len(row))
            if old_format:
                identifier, first_name, last_name, email = row[:4]
                username = "" if identifier is None else str(identifier).strip()
            else:
                first_name, last_name, email = row[:3]
                username = ""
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