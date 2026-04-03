"""
Question quality validators
Pre-validate before inserting into content_pool
"""

def validate_question(q: dict, ex_type: str) -> tuple[bool, str]:
    """
    Returns (is_valid, reason_if_invalid)
    """
    # Required fields
    required = ["question", "answer", "explanation"]
    for field in required:
        if not q.get(field) or not str(q[field]).strip():
            return False, f"missing_{field}"

    # Question length sanity
    if len(q["question"]) < 15:
        return False, "question_too_short"
    if len(q["question"]) > 600:
        return False, "question_too_long"

    # Explanation quality
    if len(q.get("explanation", "")) < 20:
        return False, "explanation_too_short"

    # Non-voice types need options
    if ex_type != "voice_practice":
        options = q.get("options", [])
        if not options or len(options) < 4:
            return False, "missing_options"

        # Answer must exist in options
        answer = q.get("answer", "")
        option_texts = [o.strip() for o in options]
        if answer.strip() not in option_texts:
            # Try partial match (A) prefix
            answer_letter = answer.strip().split(")")[0].strip() if ")" in answer else ""
            option_letters = [o.split(")")[0].strip() for o in option_texts if ")" in o]
            if answer_letter not in option_letters:
                return False, "answer_not_in_options"

    # Error spot: must have segments (A)(B)(C)(D)
    if ex_type == "error_spot":
        q_text = q["question"]
        if not any(marker in q_text for marker in ["(A)", "(B)", "(a)", "(b)", "A)", "B)"]):
            return False, "error_spot_missing_segments"

    return True, ""


def validate_batch(questions: list, ex_type: str) -> tuple[list, list]:
    """
    Returns (valid_questions, failed_questions)
    """
    valid, failed = [], []
    seen_questions = set()  # dedup within batch

    for q in questions:
        if not isinstance(q, dict):
            failed.append({"q": q, "reason": "not_a_dict"})
            continue

        # Dedup check within batch
        q_text = q.get("question", "").strip()[:100]
        if q_text in seen_questions:
            failed.append({"q": q, "reason": "duplicate_in_batch"})
            continue
        seen_questions.add(q_text)

        is_valid, reason = validate_question(q, ex_type)
        if is_valid:
            valid.append(q)
        else:
            failed.append({"q": q, "reason": reason})

    return valid, failed