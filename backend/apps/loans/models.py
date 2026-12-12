import uuid
from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.utils import timezone

from apps.common.models import SoftDeleteModel
from apps.loans.services.audit_chain import GENESIS_HASH, audit_log_insert_lock, compute_for_row


class AuditLog(models.Model):
    """Immutable, hash-chained audit trail for significant actions.

    Each row binds to its predecessor via SHA-256: tampering with any
    field (or inserting/deleting rows out of band) breaks the chain
    and is detected by the ``verify_audit_chain`` management command.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # default=timezone.now (not auto_now_add) so save() can read the value
    # before INSERT to bind it into hash_self.
    timestamp = models.DateTimeField(default=timezone.now, db_index=True, editable=False)
    # PROTECT, not SET_NULL: user_id is part of hash_self, and SET_NULL's bulk
    # UPDATE would rewrite it without rehashing and break the chain. Deactivate
    # an audited user instead of deleting them.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=50, db_index=True)
    resource_type = models.CharField(max_length=100)
    resource_id = models.CharField(max_length=255)
    details = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    hash_prev = models.CharField(
        max_length=64,
        default="",
        blank=True,
        editable=False,
        help_text="hash_self of the prior chronological row; '0'*64 for the chain root.",
    )
    hash_self = models.CharField(
        max_length=64,
        default="",
        blank=True,
        editable=False,
        help_text="SHA-256 of this row's canonical payload (including hash_prev).",
    )

    class Meta:
        ordering = ["-timestamp"]
        # Append-only: remove delete permissions
        default_permissions = ("add", "view")
        indexes = [
            models.Index(fields=["user", "-timestamp"], name="auditlog_user_timestamp"),
        ]

    def __str__(self):
        return f"[{self.timestamp}] {self.action} on {self.resource_type}({self.resource_id})"

    def save(self, *args, **kwargs):
        # Append-only chain: compute hash_prev/hash_self only on INSERT.
        # UPDATE bypasses the chain logic entirely so existing hashes stay pinned.
        if not self._state.adding:
            return super().save(*args, **kwargs)

        with transaction.atomic():
            with audit_log_insert_lock():
                # Fetch prior chain head inside the lock so we both link
                # to the right predecessor AND keep timestamps strictly
                # monotonic. Without monotonicity, two same-microsecond
                # inserts would order randomly under (timestamp, id)
                # because UUIDs aren't time-sortable — breaking the
                # chain when walked in that order.
                prior = AuditLog.objects.order_by("-timestamp", "-id").only("timestamp", "hash_self").first()
                now = timezone.now()
                if prior and prior.timestamp >= now:
                    self.timestamp = prior.timestamp + timedelta(microseconds=1)
                else:
                    self.timestamp = now
                self.hash_prev = prior.hash_self if prior and prior.hash_self else GENESIS_HASH
                self.hash_self = compute_for_row(self)
                return super().save(*args, **kwargs)


class LoanApplication(SoftDeleteModel):
    # delete() soft-deletes: the decision, bias reports and emails CASCADE
    # from this row and carry a 7-year retention (enforce_retention purges).
    # CustomerProfile does not opt in: it is one-to-one with the user, so a
    # soft-deleted row would block the get_or_create that recreates it.
    SOFT_DELETE_ON_DELETE = True

    # The applicant's facts the decision is assessed on. Frozen once the
    # pipeline has taken the application (any status but these), in the API
    # serializer and the Django admin alike: changing them would leave the
    # stored decision and its ADM explanation out of step with their inputs.
    # notes / conditions / conditions_met are post-decision workflow fields.
    DECISION_INPUT_FIELDS = (
        "annual_income",
        "credit_score",
        "loan_amount",
        "loan_term_months",
        "debt_to_income",
        "employment_length",
        "property_value",
        "deposit_amount",
        "monthly_expenses",
        "existing_credit_card_limit",
        "number_of_dependants",
        "employment_type",
        "applicant_type",
        "purpose",
        "home_ownership",
        "has_cosigner",
        "has_hecs",
        "has_bankruptcy",
        "state",
    )
    # Waiting for the pipeline: the decision inputs are still editable and a
    # customer may start the pipeline themselves.
    AWAITING_PIPELINE_STATUSES = ("pending", "queue_failed")
    # Not yet decided: waiting for, or inside, the pipeline or a review.
    OPEN_STATUSES = (*AWAITING_PIPELINE_STATUSES, "processing", "review")

    def decision_inputs_frozen(self) -> bool:
        return self.status not in self.AWAITING_PIPELINE_STATUSES

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        APPROVED = "approved", "Approved"
        DENIED = "denied", "Denied"
        REVIEW = "review", "Under Review"
        QUEUE_FAILED = "queue_failed", "Queue Dispatch Failed"

    class Purpose(models.TextChoices):
        HOME = "home", "Home Purchase"
        AUTO = "auto", "Auto Loan"
        EDUCATION = "education", "Education"
        PERSONAL = "personal", "Personal"
        BUSINESS = "business", "Business"

    class EmploymentType(models.TextChoices):
        PAYG_PERMANENT = "payg_permanent", "PAYG Permanent"
        PAYG_CASUAL = "payg_casual", "PAYG Casual"
        SELF_EMPLOYED = "self_employed", "Self-Employed"
        CONTRACT = "contract", "Contract"

    class ApplicantType(models.TextChoices):
        SINGLE = "single", "Single"
        COUPLE = "couple", "Couple"

    class HomeOwnership(models.TextChoices):
        OWN = "own", "Own"
        RENT = "rent", "Rent"
        MORTGAGE = "mortgage", "Mortgage"

    class AustralianState(models.TextChoices):
        NSW = "NSW", "New South Wales"
        VIC = "VIC", "Victoria"
        QLD = "QLD", "Queensland"
        WA = "WA", "Western Australia"
        SA = "SA", "South Australia"
        TAS = "TAS", "Tasmania"
        ACT = "ACT", "Australian Capital Territory"
        NT = "NT", "Northern Territory"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    applicant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="loan_applications")

    # Financial info
    annual_income = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(0), MaxValueValidator(10_000_000)]
    )
    credit_score = models.IntegerField(validators=[MinValueValidator(0), MaxValueValidator(1200)], db_index=True)
    loan_amount = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(0), MaxValueValidator(5_000_000)], db_index=True
    )
    loan_term_months = models.IntegerField(default=36, validators=[MinValueValidator(1), MaxValueValidator(600)])
    debt_to_income = models.DecimalField(max_digits=6, decimal_places=2, help_text="DTI ratio (e.g. 4.5 = 4.5x income)")
    employment_length = models.IntegerField(help_text="Years of employment", validators=[MinValueValidator(0)])

    # Australian lending fields
    property_value = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, help_text="Property value for LVR calculation"
    )
    deposit_amount = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, help_text="Deposit/genuine savings amount"
    )
    monthly_expenses = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, help_text="Self-declared monthly living expenses"
    )
    existing_credit_card_limit = models.DecimalField(
        max_digits=10, decimal_places=2, default=0, help_text="Total credit card limit (banks assess 3% of limit)"
    )
    number_of_dependants = models.IntegerField(default=0, validators=[MinValueValidator(0), MaxValueValidator(10)])
    employment_type = models.CharField(
        max_length=20,
        choices=EmploymentType.choices,
        default=EmploymentType.PAYG_PERMANENT,
    )
    applicant_type = models.CharField(
        max_length=10,
        choices=ApplicantType.choices,
        default=ApplicantType.SINGLE,
    )

    # NCCP consumer requirements/objectives
    consumer_objectives = models.TextField(
        blank=True,
        help_text="Consumer's stated objectives for this loan (NCCP Act s.12A)",
    )
    consumer_requirements = models.TextField(
        blank=True,
        help_text="Consumer's stated requirements and how this loan meets them",
    )
    financial_situation_notes = models.TextField(
        blank=True,
        help_text="Summary of inquiries into consumer's financial situation",
    )

    # Categorical
    purpose = models.CharField(max_length=20, choices=Purpose.choices, db_index=True)
    home_ownership = models.CharField(
        max_length=20,
        choices=HomeOwnership.choices,
    )
    has_cosigner = models.BooleanField(default=False)

    # Location
    state = models.CharField(
        max_length=3,
        choices=AustralianState.choices,
        default=AustralianState.NSW,
        help_text="Australian state/territory of the applicant",
    )

    # Bureau features (Equifax/Illion credit report data)
    num_credit_enquiries_6m = models.IntegerField(null=True, blank=True, help_text="Credit enquiries in last 6 months")
    worst_arrears_months = models.IntegerField(
        null=True, blank=True, help_text="Worst arrears in last 24 months (0-3+)"
    )
    num_defaults_5yr = models.IntegerField(null=True, blank=True, help_text="Defaults on credit file in last 5 years")
    credit_history_months = models.IntegerField(null=True, blank=True, help_text="Length of credit history in months")
    total_open_accounts = models.IntegerField(null=True, blank=True, help_text="Total open credit accounts")
    num_bnpl_accounts = models.IntegerField(null=True, blank=True, help_text="Buy-now-pay-later accounts")

    # Behavioural features (existing customer internal data)
    is_existing_customer = models.BooleanField(default=False, help_text="Existing bank customer")
    savings_balance = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, help_text="Average savings balance"
    )
    salary_credit_regularity = models.FloatField(null=True, blank=True, help_text="Salary credit regularity score 0-1")
    num_dishonours_12m = models.IntegerField(null=True, blank=True, help_text="Bounced payments in last 12 months")
    avg_monthly_savings_rate = models.FloatField(null=True, blank=True, help_text="Average monthly savings rate")
    days_in_overdraft_12m = models.IntegerField(null=True, blank=True, help_text="Days in overdraft in last 12 months")

    # Macroeconomic context at time of application
    rba_cash_rate = models.FloatField(null=True, blank=True, help_text="RBA cash rate at application date")
    unemployment_rate = models.FloatField(
        null=True, blank=True, help_text="State unemployment rate at application date"
    )
    property_growth_12m = models.FloatField(null=True, blank=True, help_text="12-month property growth for state")
    consumer_confidence = models.FloatField(null=True, blank=True, help_text="Westpac-MI Consumer Confidence Index")

    # Open Banking / Transaction Features (Plaid/Basiq-inspired)
    savings_trend_3m = models.CharField(
        max_length=10,
        null=True,
        blank=True,
        choices=[("positive", "Positive"), ("negative", "Negative"), ("flat", "Flat")],
        help_text="3-month savings trend",
    )
    discretionary_spend_ratio = models.FloatField(
        null=True, blank=True, help_text="Ratio of discretionary to essential spending"
    )
    gambling_transaction_flag = models.BooleanField(default=False, help_text="Gambling transactions detected")
    bnpl_active_count = models.IntegerField(default=0, help_text="Number of active BNPL accounts")
    overdraft_frequency_90d = models.IntegerField(default=0, help_text="Overdraft events in last 90 days")
    income_verification_score = models.FloatField(
        null=True, blank=True, help_text="0.0-1.0: declared vs observed income consistency"
    )

    # CCR (Comprehensive Credit Reporting) — mandatory since 2018
    num_late_payments_24m = models.IntegerField(
        null=True, blank=True, default=0, help_text="Late (14+ days) payments in 24-month CCR window"
    )
    worst_late_payment_days = models.IntegerField(
        null=True, blank=True, default=0, help_text="Worst arrears: 0, 14, 30, 60, 90+ days"
    )
    total_credit_limit = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, help_text="Sum of all credit limits from CCR"
    )
    credit_utilization_pct = models.FloatField(null=True, blank=True, help_text="Total balance / total credit limit")
    num_hardship_flags = models.IntegerField(
        null=True, blank=True, default=0, help_text="Financial Hardship Information flags (CCR since 2022)"
    )
    months_since_last_default = models.IntegerField(null=True, blank=True, help_text="Months since most recent default")
    num_credit_providers = models.IntegerField(
        null=True, blank=True, default=1, help_text="Count of distinct credit providers"
    )
    # BNPL-specific (NCCP Act since June 2025)
    bnpl_total_limit = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, default=0, help_text="Total BNPL credit limit"
    )
    bnpl_utilization_pct = models.FloatField(null=True, blank=True, default=0, help_text="BNPL balance / BNPL limit")
    bnpl_late_payments_12m = models.IntegerField(
        null=True, blank=True, default=0, help_text="Late BNPL payments in 12 months"
    )
    bnpl_monthly_commitment = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True, default=0, help_text="Average monthly BNPL repayment"
    )
    # CDR/Open Banking transaction features (Consumer Data Right)
    income_source_count = models.IntegerField(
        null=True, blank=True, default=1, help_text="Count of distinct income sources"
    )
    rent_payment_regularity = models.FloatField(
        null=True, blank=True, help_text="0-1: on-time rent payment consistency"
    )
    utility_payment_regularity = models.FloatField(
        null=True, blank=True, help_text="0-1: on-time utility payment consistency"
    )
    essential_to_total_spend = models.FloatField(null=True, blank=True, help_text="Essential spending / total spending")
    subscription_burden = models.FloatField(
        null=True, blank=True, help_text="Total recurring subscriptions / monthly income"
    )
    balance_before_payday = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, help_text="Average balance 3 days before salary"
    )
    min_balance_30d = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, help_text="Lowest account balance in last 30 days"
    )
    days_negative_balance_90d = models.IntegerField(
        null=True, blank=True, default=0, help_text="Days with negative balance in 90 days"
    )
    # Geographic risk
    postcode_default_rate = models.FloatField(
        null=True, blank=True, help_text="Historical default rate for postcode area"
    )
    industry_risk_tier = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        choices=[("low", "Low"), ("medium", "Medium"), ("high", "High"), ("very_high", "Very High")],
    )

    # Application integrity signals
    income_verification_gap = models.FloatField(null=True, blank=True, help_text="Declared vs verified income ratio")
    document_consistency_score = models.FloatField(null=True, blank=True, help_text="Document consistency 0-1")

    # Compliance
    has_hecs = models.BooleanField(default=False, help_text="Has HECS/HELP debt (ATO compulsory repayment)")
    has_bankruptcy = models.BooleanField(default=False, help_text="Undischarged bankrupt or within 7 years")

    # Outcome tracking (backtesting validation)
    actual_outcome = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        choices=[
            ("performing", "Performing"),
            ("arrears_30", "30-Day Arrears"),
            ("arrears_60", "60-Day Arrears"),
            ("arrears_90", "90+ Day Arrears"),
            ("default", "Default"),
            ("prepaid", "Prepaid Early"),
        ],
    )
    outcome_date = models.DateField(null=True, blank=True)
    months_to_outcome = models.IntegerField(null=True, blank=True)

    # Status
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    notes = models.TextField(blank=True)

    # Referral audit trail — populated when credit-policy overlay's
    # refer rules (P08–P12) fire. Intentionally orthogonal to the
    # customer-facing bias review queue (which stays bias-only per the
    # established product preference); admins read these via the
    # `/api/loans/referrals/` endpoint.
    class ReferralStatus(models.TextChoices):
        NONE = "none", "Not referred"
        REFERRED = "referred", "Referred to underwriter"
        CLEARED = "cleared", "Cleared by underwriter"
        ESCALATED = "escalated", "Escalated (further review)"

    referral_status = models.CharField(
        max_length=20,
        choices=ReferralStatus.choices,
        default=ReferralStatus.NONE,
        db_index=True,
        help_text="Referral state from credit-policy overlay (P08–P12); admin-only workflow.",
    )
    referral_codes = models.JSONField(
        default=list,
        blank=True,
        help_text="Policy codes (e.g. ['P09', 'P11']) that triggered referral.",
    )
    referral_rationale = models.JSONField(
        default=dict,
        blank=True,
        help_text="Code → human-readable reason map, captured at decision time for audit.",
    )

    # Legacy fields — kept for migration compatibility
    conditions = models.JSONField(
        default=list,
        blank=True,
    )
    conditions_met = models.BooleanField(
        default=False,
    )

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["applicant", "-created_at"], name="loan_applicant_created"),
        ]

    # Valid state transitions — any transition not listed here is illegal
    ALLOWED_TRANSITIONS: dict[str, list[str]] = {
        "pending": ["processing", "denied", "queue_failed"],  # queue_failed = pipeline dispatch failed
        "processing": ["approved", "denied", "review", "pending"],  # pending = prediction failure rollback
        "review": ["approved", "denied", "processing", "pending"],  # pending = regenerate, processing = retry
        "approved": ["processing"],  # allow pipeline re-run
        "denied": ["processing"],  # allow pipeline re-run
        "queue_failed": ["pending"],  # allow retry after queue dispatch failure
    }

    class InvalidStateTransition(Exception):
        """Raised when an illegal status transition is attempted."""

    def transition_to(self, new_status: str, *, user=None, details: dict | None = None) -> None:
        """Transition to a new status with validation and audit logging.

        Raises InvalidStateTransition if the transition is not allowed.
        Creates an AuditLog entry for every successful transition.
        """
        old_status = self.status
        allowed = self.ALLOWED_TRANSITIONS.get(old_status, [])
        if new_status not in allowed:
            raise self.InvalidStateTransition(
                f"Cannot transition from '{old_status}' to '{new_status}'. Allowed transitions: {allowed}"
            )
        self.status = new_status
        self.save(update_fields=["status", "updated_at"])

        AuditLog.objects.create(
            user=user,
            action="status_transition",
            resource_type="LoanApplication",
            resource_id=str(self.id),
            details={
                "from_status": old_status,
                "to_status": new_status,
                **(details or {}),
            },
        )

    def mark_queue_failed(self, *, source, user=None) -> bool:
        """Move this application from PENDING to QUEUE_FAILED after its pipeline dispatch failed.

        Guarded: only an application still waiting in PENDING moves. A dispatch
        that raised may still have reached the worker, and a run that already
        moved the application on must not be undone. Returns whether this call
        moved it.
        """
        with transaction.atomic():
            locked = type(self).objects.select_for_update().filter(pk=self.pk, status=self.Status.PENDING).first()
            if locked is None:
                return False
            locked.transition_to(self.Status.QUEUE_FAILED, user=user, details={"source": source})
        self.status, self.updated_at = locked.status, locked.updated_at
        return True

    def release_queue_failed(self, *, source, user=None) -> bool:
        """Move this application from QUEUE_FAILED back to PENDING and drop its outbox row.

        Guarded: only an application still in QUEUE_FAILED moves, because the
        outbox drain and a run started by hand can both release it; returns
        whether this call did. The move is an audited ``transition_to`` and
        the outbox row goes in the same transaction: left behind, the drain
        would dispatch the application again.
        """
        with transaction.atomic():
            locked = type(self).objects.select_for_update().filter(pk=self.pk, status=self.Status.QUEUE_FAILED).first()
            if locked is None:
                return False
            locked.transition_to(self.Status.PENDING, user=user, details={"source": source})
            PipelineDispatchOutbox.objects.filter(application_id=self.pk).delete()
        self.status, self.updated_at = locked.status, locked.updated_at
        return True

    def __str__(self):
        return f"Loan {self.id} - {self.applicant.username} - ${self.loan_amount}"


class LoanDecision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.OneToOneField(LoanApplication, on_delete=models.CASCADE, related_name="decision")
    decision = models.CharField(max_length=20, choices=[("approved", "Approved"), ("denied", "Denied")])
    confidence = models.FloatField()
    risk_score = models.FloatField(null=True, blank=True)
    risk_grade = models.CharField(
        max_length=5,
        blank=True,
        default="",
        choices=[
            ("AAA", "AAA"),
            ("AA", "AA"),
            ("A", "A"),
            ("BBB", "BBB"),
            ("BB", "BB"),
            ("B", "B"),
            ("CCC", "CCC"),
        ],
        help_text="APS 220 internal risk grade",
    )
    feature_importances = models.JSONField(default=dict)
    shap_values = models.JSONField(default=dict, blank=True)
    counterfactual_results = models.JSONField(
        default=list,
        blank=True,
        help_text="DiCE counterfactual explanations for denied applications",
    )
    decision_waterfall = models.JSONField(
        default=list,
        blank=True,
        help_text="Ordered list of decision gate results for ASIC RG 209 audit trail",
    )
    model_version = models.ForeignKey(
        "ml_engine.ModelVersion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="decisions",
        help_text="ML model version that produced this decision",
    )
    reasoning = models.TextField(blank=True)

    class HumanInvolvement(models.TextChoices):
        NONE = "none", "Solely automated"
        ASSISTED = "assisted", "Automated assessment, human review"
        OVERRIDDEN = "overridden", "Human officer override"

    human_involvement = models.CharField(
        max_length=20,
        choices=HumanInvolvement.choices,
        default=HumanInvolvement.NONE,
        help_text="Whether a human was involved in this decision (Privacy Act ADM disclosure, APP 1.7-1.9)",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    _HUMAN_INVOLVEMENT_RANK = {
        HumanInvolvement.NONE: 0,
        HumanInvolvement.ASSISTED: 1,
        HumanInvolvement.OVERRIDDEN: 2,
    }

    def __str__(self):
        return f"Decision for {self.application_id}: {self.decision} ({self.confidence:.1%})"

    def mark_human(self, kind) -> bool:
        """Record a human touch on this decision. Only promotes (NONE <
        ASSISTED < OVERRIDDEN), never downgrades. Does not save: returns True
        when the field changed so the caller can add it to update_fields."""
        rank = self._HUMAN_INVOLVEMENT_RANK
        if rank[kind] <= rank.get(self.human_involvement, 0):
            return False
        self.human_involvement = kind
        return True


class FraudCheck(models.Model):
    """Stores the results of fraud detection / velocity checks for an application."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.ForeignKey(LoanApplication, on_delete=models.CASCADE, related_name="fraud_checks")
    passed = models.BooleanField(help_text="True if no high-risk check failed")
    risk_score = models.FloatField(help_text="Composite risk score 0-1")
    checks = models.JSONField(default=list, help_text="List of individual check results")
    flagged_reasons = models.JSONField(default=list, help_text="Human-readable reasons for failed checks")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"FraudCheck for {self.application_id}: passed={self.passed} risk={self.risk_score:.2f}"


class Complaint(models.Model):
    """Customer complaint tracking per ASIC RG 271 and NCCP Act s.12CM."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        INVESTIGATING = "investigating", "Investigating"
        RESOLVED = "resolved", "Resolved"
        ESCALATED_AFCA = "escalated_afca", "Escalated to AFCA"

    class Category(models.TextChoices):
        DECISION = "decision", "Loan Decision"
        SERVICE = "service", "Service Quality"
        PRIVACY = "privacy", "Privacy Concern"
        DISCRIMINATION = "discrimination", "Discrimination"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    complainant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="complaints",
    )
    loan_application = models.ForeignKey(
        "LoanApplication",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="complaints",
    )
    category = models.CharField(max_length=20, choices=Category.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    subject = models.CharField(max_length=200)
    description = models.TextField()
    resolution = models.TextField(blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    sla_deadline = models.DateTimeField(
        null=True,
        blank=True,
        help_text="ASIC RG 271: 21 days for credit complaints, 30 days for standard",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["complainant", "status"], name="complaint_user_status"),
        ]

    def __str__(self):
        return f"Complaint {self.id} - {self.get_status_display()}"


class PipelineDispatchOutbox(models.Model):
    """Outbox row for loan applications whose Celery dispatch failed.

    A beat task drains this table on a 60s cadence. Rows that reach
    MAX_DISPATCH_ATTEMPTS remain for operator visibility — they are NOT
    retried further by the automated loop.
    """

    MAX_DISPATCH_ATTEMPTS = 5

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.OneToOneField(
        LoanApplication,
        on_delete=models.CASCADE,
        related_name="dispatch_outbox",
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True, default="")
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Pipeline Dispatch Outbox Entry"
        verbose_name_plural = "Pipeline Dispatch Outbox"
        ordering = ["created_at"]

    def __str__(self):
        return f"outbox<{self.application_id}> attempts={self.attempts}"


class DecisionReview(models.Model):
    """Customer-initiated request for human review of an automated decision.

    Implements the ADM "right to human review" (Privacy Act APP, Voluntary AI
    Safety Standard contestability guardrail). Deliberately ORTHOGONAL to:
      * the bias-detection escalation queue (model-triggered, bias-only), and
      * `Complaint` (RG 271 grievance + AFCA escalation).
    On `UPHELD` the customer is pointed to the existing Complaint->AFCA path;
    on `OVERTURNED` an officer override re-decides via the locked service in
    `loans/services/decision_review.py`.
    """

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        UNDER_REVIEW = "under_review", "Under review"
        UPHELD = "upheld", "Decision upheld"
        OVERTURNED = "overturned", "Decision overturned"
        WITHDRAWN = "withdrawn", "Withdrawn by applicant"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.ForeignKey(LoanApplication, on_delete=models.CASCADE, related_name="decision_reviews")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="decision_reviews"
    )
    reason = models.TextField(help_text="Why the applicant believes the decision is wrong")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED, db_index=True)
    assigned_officer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_decision_reviews",
    )
    resolution_note = models.TextField(blank=True)
    outcome_decision = models.CharField(max_length=20, blank=True, default="")
    sla_deadline = models.DateTimeField(null=True, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-requested_at"]
        indexes = [models.Index(fields=["status", "-requested_at"], name="decisionreview_status_req")]

    def __str__(self):
        return f"DecisionReview {self.id} - {self.get_status_display()}"
