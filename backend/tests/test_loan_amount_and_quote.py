"""Loan input bounds and the rate the staff detail view quotes.

A $0 loan used to pass the API, get approved and trigger an approval email,
and the staff Repayment Estimator showed a hardcoded 6.5% while the approval
email quoted the priced rate.
"""

from decimal import Decimal

import pytest

from apps.email_engine.services.pricing import calculate_loan_pricing
from apps.loans.models import LoanDecision

VALID = {
    "annual_income": "80000.00",
    "credit_score": 700,
    "loan_amount": "20000.00",
    "loan_term_months": 36,
    "debt_to_income": "1.00",
    "employment_length": 3,
    "purpose": "personal",
    "home_ownership": "rent",
    "employment_type": "payg_permanent",
    "applicant_type": "single",
    "state": "NSW",
}


@pytest.fixture
def officer_client(api_client, officer_user):
    api_client.force_authenticate(officer_user)
    return api_client


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("loan_amount", "0"),
        ("loan_amount", "-100"),
        ("debt_to_income", "-1"),
        ("debt_to_income", "15.01"),
    ],
)
def test_create_rejects_out_of_range_inputs(officer_client, field, value):
    response = officer_client.post("/api/v1/loans/", {**VALID, field: value}, format="json")

    assert response.status_code == 400
    assert field in response.data


@pytest.mark.django_db
def test_detail_quotes_the_priced_rate_for_an_approved_decision(officer_client, sample_application):
    LoanDecision.objects.create(application=sample_application, decision="approved", confidence=0.95)

    decision = officer_client.get(f"/api/v1/loans/{sample_application.id}/").data["decision"]

    pricing = calculate_loan_pricing(sample_application)
    assert Decimal(str(decision["quoted_rate"]["interest_rate"])) == Decimal(str(pricing["interest_rate_number"]))
    assert decision["quoted_rate"]["comparison_rate"] == pricing["comparison_rate_number"]
    assert decision["quoted_rate"]["comparison_benchmark"] == pricing["comparison_benchmark"]


@pytest.mark.django_db
def test_list_skips_pricing(officer_client, sample_application):
    LoanDecision.objects.create(application=sample_application, decision="approved", confidence=0.95)

    row = officer_client.get("/api/v1/loans/").data["results"][0]

    assert row["decision"]["quoted_rate"] is None


@pytest.mark.django_db
def test_detail_quotes_no_rate_for_a_denied_decision(officer_client, sample_application):
    LoanDecision.objects.create(application=sample_application, decision="denied", confidence=0.2)

    decision = officer_client.get(f"/api/v1/loans/{sample_application.id}/").data["decision"]

    assert decision["quoted_rate"] is None
