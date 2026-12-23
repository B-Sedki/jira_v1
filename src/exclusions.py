def normalize_exclusion_text(text):
    return " ".join(str(text).split()).casefold()


def contains_excluded_phrase(text, phrases):
    normalized_text = normalize_exclusion_text(text)
    return any(
        normalize_exclusion_text(phrase) in normalized_text
        for phrase in phrases
        if str(phrase).strip()
    )
