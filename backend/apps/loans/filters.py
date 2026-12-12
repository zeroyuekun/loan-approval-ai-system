import django_filters

from .models import AuditLog, LoanApplication


class LoanApplicationFilter(django_filters.FilterSet):
    applicant = django_filters.NumberFilter(field_name="applicant_id")
    status = django_filters.ChoiceFilter(choices=LoanApplication.Status.choices)
    purpose = django_filters.ChoiceFilter(choices=LoanApplication.Purpose.choices)
    credit_score_min = django_filters.NumberFilter(field_name="credit_score", lookup_expr="gte")
    credit_score_max = django_filters.NumberFilter(field_name="credit_score", lookup_expr="lte")
    loan_amount_min = django_filters.NumberFilter(field_name="loan_amount", lookup_expr="gte")
    loan_amount_max = django_filters.NumberFilter(field_name="loan_amount", lookup_expr="lte")
    created_after = django_filters.DateTimeFilter(field_name="created_at", lookup_expr="gte")
    created_before = django_filters.DateTimeFilter(field_name="created_at", lookup_expr="lte")
    requires_human_review = django_filters.BooleanFilter(method="filter_human_review")

    class Meta:
        model = LoanApplication
        fields = ["status", "purpose"]

    def filter_human_review(self, queryset, name, value):
        """Filter to applications under human review, or to the rest.

        An application stays out once a later run has decided it, even if an
        older run of it was escalated.
        """
        from apps.agents.services import review_case

        under_review = review_case.under_review_applications().values("pk")
        if value:
            return queryset.filter(pk__in=under_review)
        return queryset.exclude(pk__in=under_review)


class AuditLogFilter(django_filters.FilterSet):
    action = django_filters.CharFilter()
    resource_type = django_filters.CharFilter()
    timestamp_after = django_filters.DateTimeFilter(field_name="timestamp", lookup_expr="gte")
    timestamp_before = django_filters.DateTimeFilter(field_name="timestamp", lookup_expr="lte")

    class Meta:
        model = AuditLog
        fields = ["action", "resource_type"]
