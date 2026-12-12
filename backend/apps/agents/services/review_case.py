"""Review case: an application held for a human because its decision email failed the bias screen.

A review case is a pair of statuses. The application is REVIEW and its latest
run is ESCALATED while the case is open, or RUNNING once a reviewer has acted
and the resume is applying the outcome (claimed). This module opens a case,
puts a claimed case back in the queue, and answers which applications are in
review. Callers do not set either status for these steps themselves.

Lock order, wherever both rows are locked: the run, then the application.
Reviewer actions on an open case (claim, deny, regenerate) live in
``human_review_actions``; the resume that applies them lives in
``human_review_handler``.
"""

import logging

from django.db import transaction
from django.db.models import OuterRef, Q, QuerySet, Subquery

from apps.agents.models import AgentRun
from apps.loans.models import LoanApplication

logger = logging.getLogger("agents.review_case")


def open_case_applications() -> QuerySet:
    """Applications with an open review case: REVIEW, and the latest run ESCALATED.

    An older ESCALATED run says nothing once a later run exists, and a claimed
    case (latest run RUNNING) is being resumed, so neither is listed.
    """
    return LoanApplication.objects.filter(status=LoanApplication.Status.REVIEW).filter(pk__in=_latest_run_escalated())


def open_case_runs() -> QuerySet:
    """The ESCALATED run of each open review case (one per application)."""
    latest_run_id = (
        AgentRun.objects.filter(application_id=OuterRef("application_id")).order_by("-created_at").values("id")[:1]
    )
    return AgentRun.objects.filter(
        status=AgentRun.Status.ESCALATED,
        application__status=LoanApplication.Status.REVIEW,
        id=Subquery(latest_run_id),
    )


def under_review_applications() -> QuerySet:
    """Applications under review: REVIEW, or the latest run still ESCALATED.

    Wider than an open case: it includes a claimed case, and an application a
    batch recheck has just returned to PENDING whose new run has not started.
    No decision email is sent for these outside the review.
    """
    return LoanApplication.objects.filter(Q(status=LoanApplication.Status.REVIEW) | Q(pk__in=_latest_run_escalated()))


def is_under_review(application_id) -> bool:
    return under_review_applications().filter(pk=application_id).exists()


def escalate(application, agent_run, *, source, details=None) -> None:
    """Open a review case: the application goes to REVIEW and the run to ESCALATED.

    An application already in REVIEW stays there. Any other move is an audited
    ``transition_to``, so an application another path has decided raises
    ``LoanApplication.InvalidStateTransition`` and nothing changes. The caller
    finalizes the run (steps, timing) as before.
    """
    with transaction.atomic():
        locked = LoanApplication.objects.select_for_update().get(pk=application.pk)
        if locked.status != LoanApplication.Status.REVIEW:
            locked.transition_to(
                LoanApplication.Status.REVIEW,
                details={"source": source, "agent_run_id": str(agent_run.pk), **(details or {})},
            )
        agent_run.status = AgentRun.Status.ESCALATED
        agent_run.save(update_fields=["status", "updated_at"])
    application.status, application.updated_at = locked.status, locked.updated_at


def return_to_queue(agent_run_id, error) -> bool:
    """Put a claimed case back in the queue: its RUNNING run becomes ESCALATED again.

    The review view claims the run before dispatching the resume. If the
    resume then dies, the application is still REVIEW but no open case lists
    it, so nothing could act on it. No-op, returning False, once the resume
    has moved the application on or the run is no longer the claimed one.
    """
    with transaction.atomic():
        run = AgentRun.objects.select_for_update().filter(pk=agent_run_id).first()
        if run is None or run.status != AgentRun.Status.RUNNING:
            return False
        in_review = (
            LoanApplication.objects.select_for_update()
            .filter(pk=run.application_id, status=LoanApplication.Status.REVIEW)
            .exists()
        )
        if not in_review:
            return False
        run.status = AgentRun.Status.ESCALATED
        run.error = str(error)[:2000]
        run.save(update_fields=["status", "error", "updated_at"])
    logger.warning("Agent run %s: resume failed, returned to the review queue", agent_run_id)
    return True


def lock_open_case(application_id):
    """Lock an open case's latest run and its application, in that order.

    Returns ``(run, application)``, or None when the application no longer has
    an open case (a reviewer may have claimed it since it was listed). Call
    inside ``transaction.atomic()``.
    """
    run = AgentRun.objects.select_for_update().latest_for(application_id)
    if run is None or run.status != AgentRun.Status.ESCALATED:
        return None
    application = (
        LoanApplication.objects.select_for_update()
        .filter(pk=application_id, status=LoanApplication.Status.REVIEW)
        .first()
    )
    if application is None:
        return None
    return run, application


def _latest_run_escalated():
    """Subquery: ids of applications whose latest run is ESCALATED."""
    return (
        LoanApplication.objects.annotate(latest_run_status=AgentRun.objects.latest_status_subquery())
        .filter(latest_run_status=AgentRun.Status.ESCALATED)
        .values("pk")
    )
