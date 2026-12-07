from pydantic import ValidationError

from ledgerlingo.models import QueryValidation, StructuredQuery


def validate_query(query: StructuredQuery) -> QueryValidation:
    """Validate query consistency before the initial calculation stub."""
    try:
        StructuredQuery.model_validate(query.model_dump())
    except ValidationError:
        return QueryValidation(
            is_valid=False, feedback=["The structured query contains invalid evidence."]
        )
    return QueryValidation(is_valid=True)
