"""Build per-question corrections and the notion-based exercise summary."""


def notion_label(question):
    """Return the notion shown in the bilan, with a deterministic fallback."""
    return (question.notion or "").strip() or f"Question {question.order}"


def _normalize(value):
    return str(value if value is not None else "").strip().casefold()


def _display_list(values):
    shown = [str(value).strip() or "(vide)" for value in values]
    return " | ".join(shown) if shown else "(vide)"


def _display_words(values):
    shown = [str(value).strip() or "(vide)" for value in values]
    return " ".join(shown) if shown else "(vide)"


def _record(question, status="skipped", submitted="", expected="", errors=None, feedback=""):
    return {
        "question_id": question.id,
        "order": question.order,
        "text": question.text,
        "question_type": question.question_type,
        "notion": notion_label(question),
        "correction": (question.correction or "").strip(),
        "status": status,
        "submitted": submitted,
        "expected": expected,
        "errors": list(errors or []),
        "feedback": feedback,
    }


def expected_answer_text(question):
    """Return a readable expected answer for a skipped question."""
    if question.question_type == "ORDER_WORDS":
        return _display_words(question.payload.get("words", []))
    if question.question_type == "FILL_BLANK":
        return _display_list(question.payload.get("answers", []))
    if question.question_type == "POSITION_SLOTS":
        return _display_list(
            [
                position.get("answer", "")
                for position in question.payload.get("positions", [])
            ]
        )
    if question.question_type == "WRITTEN":
        return question.expected_answer or ""
    return " / ".join(
        question.choices.filter(is_correct=True).values_list("text", flat=True)
    )


def skipped_record(question):
    """Build the feedback entry for a question the student left aside."""
    return _record(
        question,
        status="skipped",
        expected=expected_answer_text(question),
    )


def choice_record(question, choice):
    """Grade a choice question and describe the selected and expected answers."""
    expected = " / ".join(
        question.choices.filter(is_correct=True).values_list("text", flat=True)
    )
    status = "correct" if choice.is_correct else "incorrect"
    record = _record(
        question,
        status=status,
        submitted=choice.text,
        expected=expected,
    )
    return record, 1.0 if choice.is_correct else 0.0


def order_words_record(question, submitted_words):
    """Grade an ordered-words question and point at each wrong position."""
    expected_words = [str(word) for word in question.payload.get("words", [])]
    submitted = [str(word) for word in submitted_words]
    errors = []
    for index in range(max(len(expected_words), len(submitted))):
        submitted_word = submitted[index] if index < len(submitted) else ""
        expected_word = expected_words[index] if index < len(expected_words) else ""
        if submitted_word != expected_word:
            errors.append(
                {
                    "label": f"Position {index + 1}",
                    "submitted": submitted_word or "(vide)",
                    "expected": expected_word or "(aucun mot)",
                }
            )
    status = "correct" if submitted == expected_words else "incorrect"
    record = _record(
        question,
        status=status,
        submitted=_display_words(submitted),
        expected=_display_words(expected_words),
        errors=errors,
    )
    return record, 1.0 if status == "correct" else 0.0


def fill_blank_record(question, submitted_answers):
    """Grade a fill-blank question and locate each wrong blank."""
    expected_answers = [
        str(answer) for answer in question.payload.get("answers", [])
    ]
    submitted = [str(answer) for answer in submitted_answers]
    errors = []
    for index in range(max(len(expected_answers), len(submitted))):
        submitted_value = submitted[index] if index < len(submitted) else ""
        expected_value = expected_answers[index] if index < len(expected_answers) else ""
        if _normalize(submitted_value) != _normalize(expected_value):
            errors.append(
                {
                    "label": f"Trou {index + 1}",
                    "submitted": submitted_value.strip() or "(vide)",
                    "expected": expected_value or "(aucune réponse)",
                }
            )
    correct = (
        bool(expected_answers)
        and [_normalize(value) for value in submitted]
        == [_normalize(value) for value in expected_answers]
    )
    record = _record(
        question,
        status="correct" if correct else "incorrect",
        submitted=_display_list(submitted),
        expected=_display_list(expected_answers),
        errors=errors,
    )
    return record, 1.0 if correct else 0.0


def position_slots_record(question, submitted_answers):
    """Grade reserved positions and locate each wrong slot."""
    positions = list(question.payload.get("positions", []))
    expected_answers = [
        str(position.get("answer", "")) for position in positions
    ]
    submitted = [str(answer) for answer in submitted_answers]
    errors = []
    for index in range(max(len(expected_answers), len(submitted))):
        submitted_value = submitted[index] if index < len(submitted) else ""
        expected_value = expected_answers[index] if index < len(expected_answers) else ""
        if _normalize(submitted_value) != _normalize(expected_value):
            position = positions[index] if index < len(positions) else {}
            label = position.get("label") or f"Position {index + 1}"
            errors.append(
                {
                    "label": label,
                    "submitted": submitted_value.strip() or "(vide)",
                    "expected": expected_value or "(aucune réponse)",
                }
            )
    correct = (
        bool(expected_answers)
        and [_normalize(value) for value in submitted]
        == [_normalize(value) for value in expected_answers]
    )
    record = _record(
        question,
        status="correct" if correct else "incorrect",
        submitted=_display_list(submitted),
        expected=_display_list(expected_answers),
        errors=errors,
    )
    return record, 1.0 if correct else 0.0


def written_record(question, submitted, fraction, feedback):
    """Build the feedback entry for an AI-graded written answer."""
    if fraction >= 1:
        status = "correct"
    elif fraction > 0:
        status = "partial"
    else:
        status = "incorrect"
    record = _record(
        question,
        status=status,
        submitted=str(submitted).strip(),
        expected=question.expected_answer or "",
        feedback=(feedback or "").strip(),
    )
    return record, float(fraction)


def build_bilan(records):
    """Summarise the attempt by notions, in question order.

    The first gap is the priority: a wrong or skipped first question means its
    notion must be reworked first; otherwise previous notions are acquired and
    the current gap is targeted.
    """
    total = len(records)
    correct = [record for record in records if record["status"] == "correct"]
    incorrect = [
        record for record in records if record["status"] == "incorrect"
    ]
    partial = [record for record in records if record["status"] == "partial"]
    skipped = [record for record in records if record["status"] == "skipped"]
    gaps = [
        record for record in records if record["status"] != "correct"
    ]

    mastered = []
    for record in correct:
        if record["notion"] not in mastered:
            mastered.append(record["notion"])

    to_review = []
    seen_notions = set()
    for record in gaps:
        if record["notion"] in seen_notions:
            continue
        seen_notions.add(record["notion"])
        to_review.append(
            {
                "question_id": record["question_id"],
                "question_order": record["order"],
                "notion": record["notion"],
                "status": record["status"],
                "correction": record["correction"],
            }
        )

    if not gaps:
        summary = "Tout est juste : les notions de l'exercice sont maîtrisées."
    else:
        first = gaps[0]
        first_index = records.index(first)
        if first["status"] == "skipped":
            if first_index == 0:
                summary = (
                    "La première question n'a pas été répondue : il faut "
                    f"reprendre la notion « {first['notion']} »."
                )
            else:
                summary = (
                    "Les questions précédentes sont justes, mais la notion "
                    f"« {first['notion']} » n'est pas maîtrisée (question "
                    "laissée de côté)."
                )
        elif first["status"] == "partial":
            if first_index == 0:
                summary = (
                    "La première question est partiellement réussie : la notion "
                    f"« {first['notion']} » est à consolider."
                )
            else:
                summary = (
                    "Les questions précédentes sont justes, mais la notion "
                    f"« {first['notion']} » est à consolider."
                )
        elif first_index == 0:
            summary = (
                "La première question est fausse : il faut reprendre la notion "
                f"« {first['notion']} »."
            )
        else:
            summary = (
                "Les questions précédentes sont justes, mais la notion "
                f"« {first['notion']} » est à reprendre."
            )

        later_notions = []
        for gap in gaps[1:]:
            if (
                gap["notion"] != first["notion"]
                and gap["notion"] not in later_notions
            ):
                later_notions.append(gap["notion"])
        if later_notions:
            listed = ", ".join(f"« {notion} »" for notion in later_notions)
            summary += f" À revoir aussi : {listed}."

    return {
        "total": total,
        "answered": total - len(skipped),
        "correct": len(correct),
        "incorrect": len(incorrect),
        "partial": len(partial),
        "skipped": len(skipped),
        "mastered": mastered,
        "to_review": to_review,
        "priority": to_review[0] if to_review else None,
        "summary": summary,
    }
