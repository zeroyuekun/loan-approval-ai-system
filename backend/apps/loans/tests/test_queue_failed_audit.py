"""A failed pipeline dispatch moves the application to QUEUE_FAILED through transition_to.

The move is validated against ALLOWED_TRANSITIONS and writes a status_transition
AuditLog row, like every other status change. It only applies to an application
still waiting in PENDING: a dispatch that raised may still have reached the
worker, and a run that already moved the application on must not be undone.
"""

from unittest.mock import MagicMock, patch

import pytest

from apps.loans.tests.test_outbox_drain import _make_application


def _dispatch_with_broker_down(app):
    from apps.loans.tasks import dispatch_pipeline_or_queue_failed

    task = MagicMock()
    task.delay.side_effect = ConnectionError("broker down")
    with patch("apps.agents.tasks.orchestrate_pipeline_task", task):
        dispatch_pipeline_or_queue_failed(app, source="api")


@pytest.mark.django_db
def test_dispatch_failure_moves_pending_to_queue_failed_with_an_audit_row(django_user_model):
    from apps.loans.models import AuditLog, LoanApplication, PipelineDispatchOutbox

    app = _make_application(django_user_model, status=LoanApplication.Status.PENDING, suffix="_qf_audit")

    _dispatch_with_broker_down(app)

    app.refresh_from_db()
    assert app.status == LoanApplication.Status.QUEUE_FAILED
    assert PipelineDispatchOutbox.objects.filter(application=app).exists()
    audit = AuditLog.objects.get(action="status_transition", resource_id=str(app.pk))
    assert audit.details["from_status"] == "pending"
    assert audit.details["to_status"] == "queue_failed"
    assert audit.details["source"] == "api"


@pytest.mark.django_db
def test_dispatch_failure_leaves_an_application_that_already_moved_on(django_user_model):
    from apps.loans.models import AuditLog, LoanApplication

    app = _make_application(django_user_model, status=LoanApplication.Status.PROCESSING, suffix="_qf_moved")

    _dispatch_with_broker_down(app)

    app.refresh_from_db()
    assert app.status == LoanApplication.Status.PROCESSING
    assert not AuditLog.objects.filter(action="status_transition", resource_id=str(app.pk)).exists()
