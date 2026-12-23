"""Atelier du concepteur : séquences, séances, quiz, propositions d'activités."""






INTENTION = {
    "tags": "binaire, logique",
    "objectives": "Convertir un nombre du décimal vers le binaire.",
    "modalities": "Deux séances en début d'année.",
    "credits": "1",
    "points": "100",
    "challenge_level3_points": "3",
    # Formulaires des séances prévisionnelles : aucun ici
    "planned_sessions-TOTAL_FORMS": "0",
    "planned_sessions-INITIAL_FORMS": "0",
}


class StubDeepSeekService:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def complete(self, system, user, max_tokens=300):
        self.calls.append((system, user, max_tokens))
        return self.response


SEQUENCE_PLAN = {
    "schema_version": 1,
    "name": "Binaire",
    "objectives": "Compter en binaire.",
    "tags": "binaire",
    "planned_sessions": [
        {"name": "Découverte", "objective": "Compter", "session_type": "COURSE"},
        {"name": "Travaux pratiques", "session_type": "TP"},
    ],
}


SESSION_PLAN = {
    "schema_version": 1,
    "sessions": [
        {"name": "Séance ajoutée", "objective": "Convertir", "session_type": "TD"},
    ],
}


SESSION_DETAIL_PLAN = {
    "schema_version": 1,
    "phases": [
        {
            "name": "Mise en situation",
            "duration_minutes": 10,
            "instructions": "Présenter le binaire.",
        },
        {
            "name": "Exercice",
            "instructions": "Faire l'exercice.",
            "activity": {
                "type": "EXERCISE",
                "title": "Conversion",
                "content": "Convertir 5 en binaire.",
            },
        },
    ],
}

