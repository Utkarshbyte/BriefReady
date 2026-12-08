from app.schemas.analysis import EvidenceSpan, RequirementOut


def find_all_occurrences(source_text: str, quote: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    while True:
        idx = source_text.find(quote, start)
        if idx == -1:
            break
        spans.append((idx, idx + len(quote)))
        start = idx + 1
    return spans


def validate_requirement_evidence(
    source_text: str, req: RequirementOut
) -> RequirementOut:
    # Missing items have no source quote in the client message by definition
    if req.status == "missing":
        req.source_quote = None
        req.evidence_verified = False
        req.evidence_spans = []
        return req

    quote = (req.source_quote or "").strip()
    if not quote:
        req.evidence_verified = False
        req.evidence_spans = []
        if req.status == "confirmed":
            req.status = "unclear"
            req.reason = req.reason or "Downgraded: no source quote provided by extractor."
        return req

    matches = find_all_occurrences(source_text, quote)

    if not matches:
        req.evidence_verified = False
        req.evidence_spans = []
        if req.status == "confirmed":
            req.status = "unclear"
        prefix = f"{req.reason} | " if req.reason else ""
        req.reason = prefix + "Quote could not be verified verbatim in original request."
        return req

    multiple = len(matches) > 1
    req.source_quote = quote
    req.evidence_verified = True
    req.evidence_spans = [
        EvidenceSpan(
            quote=quote,
            start=start,
            end=end,
            verified=True,
            multiple_matches=multiple,
        )
        for start, end in matches
    ]

    if multiple and req.status == "confirmed":
        req.status = "unclear"
        prefix = f"{req.reason} | " if req.reason else ""
        req.reason = prefix + "Quoted phrase appears multiple times; confirm exact context."

    return req