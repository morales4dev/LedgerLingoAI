from ledgerlingo.models import FinancialResult, StructuredQuery


def report_result(result: FinancialResult, query: StructuredQuery) -> str:
    """Render the result and the parameters used for its calculation."""
    metrics = ", ".join(metric.replace("_", " ") for metric in query.metrics)
    filters = ", ".join(
        f"{dimension.replace('_', ' ')}: {value}"
        for dimension, value in query.filters.items()
    )
    grouping = [dimension.replace("_", " ") for dimension in query.group_by]
    if query.time_grain is not None:
        grouping.append(query.time_grain)
    lines = [
        f"The result is {result.amount}.",
        f"Metrics: {metrics}.",
        f"Period: {query.period.label} ({query.period.start_date} to "
        f"{query.period.end_date_exclusive}, end exclusive).",
        f"Filters: {filters}.",
        f"Grouping: {', '.join(grouping) if grouping else 'none'}.",
    ]
    for dimension, detail in query.resolution_details.items():
        label = dimension.replace("_", " ")
        if detail.match_type == "partial":
            lines.append(
                f"{label}: {detail.member} is a partial match for "
                f"'{detail.search_term}'."
            )
        elif detail.match_type == "sole_company":
            lines.append(f"{label}: {detail.member} was the sole company available.")
    return "\n".join(lines)
