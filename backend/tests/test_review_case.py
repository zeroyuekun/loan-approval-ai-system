"""The review case lifecycle: which applications are in review, and the moves that open and requeue a case.

Each scenario builds runs with explicit, increasing ``created_at`` values so
"latest run" never depends on insert timing.
"""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.agents.models import AgentRun, BiasReport
from apps.agents.services import review_case
from apps.loans.filters import LoanApplicationFilter
from apps.loans.models import AuditLog, LoanApplication

pytestmark = pytest.mark.django_db


def _runs(application, *statuses):
    """Create runs oldest first; the last status is the latest run."""
    base = timezone.now() - timedelta(hours=1)
    runs = []
    for i, status in enumerate(statuses):
        run = AgentRun.objects.create(application=application, status=status)
        AgentRun.objects.filter(pk=run.pk).update(created_at=base + timedelta(minutes=i))
        runs.append(run)
    return runs


def _set_status(application, status):
    LoanApplication.objects.filter(pk=application.pk).update(status=status)
    application.refresh_from_db()


def _flag(run):
    BiasReport.objects.create(agent_run=run, report_type="decision", bias_score=70, analysis="", flagged=True)


# --- which applications are in review ---------------------------------------

STATES = [
    # (application status, runs oldest -> latest, open case, under review)
    ("review", ["escalated"], True, True),
    ("review", ["running"], False, True),  # claimed: being resumed
    ("pending", ["escalated"], False, True),  # batch recheck before the new run starts
    ("approved", ["escalated", "completed"], False, False),  # stale escalated run
    ("review", ["escalated", "completed"], False, True),
    ("approved", ["completed"], False, False),
]


@pytest.mark.parametrize(("app_status", "run_statuses", "is_open", "under_review"), STATES)
def test_case_queries_agree_on_each_state(sample_application, app_status, run_statuses, is_open, under_review):
    _set_status(sample_application, app_status)
    _runs(sample_application, *run_statuses)

    assert review_case.open_case_applications().filter(pk=sample_application.pk).exists() is is_open
    assert review_case.open_case_runs().filter(application=sample_application).exists() is is_open
    assert review_case.is_under_review(sample_application.pk) is under_review

    in_filter = LoanApplicationFilter({"requires_human_review": "true"}, queryset=LoanApplication.objects.all()).qs
    out_filter = LoanApplicationFilter({"requires_human_review": "false"}, queryset=LoanApplication.objects.all()).qs
    assert in_filter.filter(pk=sample_application.pk).exists() is under_review
    assert out_filter.filter(pk=sample_application.pk).exists() is not under_review


def test_open_case_runs_lists_only_the_latest_run(sample_application):
    _set_status(sample_application, "review")
    older, latest = _runs(sample_application, "escalated", "escalated")

    assert list(review_case.open_case_runs().values_list("pk", flat=True)) == [latest.pk]


def test_a_stale_escalated_run_does_not_hold_the_decision_email(sample_application):
    from apps.email_engine.services.decision_email import bias_hold_reason

    _set_status(sample_application, "approved")
    _runs(sample_application, "escalated", "completed")

    assert bias_hold_reason(sample_application.pk) is None


def test_the_review_queue_hides_a_flagged_stale_run(admin_user, sample_application):
    from rest_framework.test import APIClient

    _set_status(sample_application, "approved")
    stale, _ = _runs(sample_application, "escalated", "completed")
    _flag(stale)

    client = APIClient()
    client.force_authenticate(admin_user)
    response = client.get("/api/v1/agents/runs/", {"status": "escalated"})

    assert response.status_code == 200
    assert response.json()["count"] == 0


# --- escalate ---------------------------------------------------------------


def test_escalate_moves_a_processing_application_to_review_with_an_audit_row(sample_application):
    _set_status(sample_application, "processing")
    (run,) = _runs(sample_application, "running")

    review_case.escalate(sample_application, run, source="test", details={"bias_score": 70})

    sample_application.refresh_from_db()
    run.refresh_from_db()
    assert sample_application.status == "review"
    assert run.status == "escalated"
    audit = AuditLog.objects.get(action="status_transition", resource_id=str(sample_application.pk))
    assert audit.details["from_status"] == "processing"
    assert audit.details["source"] == "test"
    assert audit.details["bias_score"] == 70
    assert audit.details["agent_run_id"] == str(run.pk)


def test_escalate_leaves_an_application_already_in_review(sample_application):
    _set_status(sample_application, "review")
    (run,) = _runs(sample_application, "running")

    review_case.escalate(sample_application, run, source="test")

    run.refresh_from_db()
    assert run.status == "escalated"
    assert not AuditLog.objects.filter(resource_id=str(sample_application.pk)).exists()


def test_escalate_refuses_to_reopen_a_decided_application(sample_application):
    _set_status(sample_application, "approved")
    (run,) = _runs(sample_application, "running")

    with pytest.raises(LoanApplication.InvalidStateTransition):
        review_case.escalate(sample_application, run, source="test")

    sample_application.refresh_from_db()
    run.refresh_from_db()
    assert sample_application.status == "approved"
    assert run.status == "running"


# --- return_to_queue ----------------------------------------------------------


def test_return_to_queue_reopens_a_claimed_case(sample_application):
    _set_status(sample_application, "review")
    (run,) = _runs(sample_application, "running")

    assert review_case.return_to_queue(run.pk, "worker died") is True

    run.refresh_from_db()
    assert run.status == "escalated"
    assert run.error == "worker died"
    assert review_case.open_case_applications().filter(pk=sample_application.pk).exists()


@pytest.mark.parametrize(("app_status", "run_status"), [("approved", "running"), ("review", "completed")])
def test_return_to_queue_is_a_no_op_once_the_case_moved_on(sample_application, app_status, run_status):
    _set_status(sample_application, app_status)
    (run,) = _runs(sample_application, run_status)

    assert review_case.return_to_queue(run.pk, "worker died") is False

    run.refresh_from_db()
    assert run.status == run_status


def test_lock_open_case_returns_none_for_a_claimed_case(sample_application):
    from django.db import transaction

    _set_status(sample_application, "review")
    _runs(sample_application, "running")

    with transaction.atomic():
        assert review_case.lock_open_case(sample_application.pk) is None
