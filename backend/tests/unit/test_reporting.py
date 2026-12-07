from decimal import Decimal

from ledgerlingo.models import FinancialResult, StructuredQuery
from ledgerlingo.reporting import report_result


def test_report_result_formats_fixed_amount_in_english(
    valid_structured_query: StructuredQuery,
) -> None:
    result = FinancialResult(amount=Decimal("68"))

    answer = report_result(result, valid_structured_query)

    assert "The result is 68." in answer
    assert "gross profit" in answer
    assert "2024-01-01" in answer and "2025-01-01" in answer
    assert "company code: ACME" in answer


def test_report_result_preserves_decimal_places(
    valid_structured_query: StructuredQuery,
) -> None:
    result = FinancialResult(amount=Decimal("68.10"))

    answer = report_result(result, valid_structured_query)

    assert "The result is 68.10." in answer


def test_report_result_explains_partial_match_default_and_grouping(
    valid_structured_query: StructuredQuery,
) -> None:
    payload = valid_structured_query.model_dump()
    payload.update(
        filters={"company_code": "2000", "cost_center": "CC1000"},
        group_by=["profit_center"],
        time_grain="month",
        resolution_details={
            "company_code": {"member": "2000", "match_type": "sole_company"},
            "cost_center": {
                "member": "CC1000",
                "match_type": "partial",
                "search_term": "1000",
            },
        },
    )
    query = StructuredQuery.model_validate(payload)

    answer = report_result(FinancialResult(amount=Decimal("68")), query)

    assert "cost center: CC1000" in answer
    assert "1000" in answer and "partial" in answer.lower()
    assert "2000" in answer and "sole" in answer.lower()
    assert "profit center" in answer and "month" in answer
