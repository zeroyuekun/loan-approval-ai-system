from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import CustomerProfile
from apps.accounts.policy import is_staff_role
from apps.accounts.serializers import UserSerializer
from apps.common.http import client_ip
from utils.pii_masking import PIIMaskingMixin, mask_credit_score, mask_currency

from .models import AuditLog, Complaint, DecisionReview, FraudCheck, LoanApplication, LoanDecision


class LoanDecisionSerializer(serializers.ModelSerializer):
    model_version = serializers.SerializerMethodField()
    model_version_name = serializers.SerializerMethodField()
    quoted_rate = serializers.SerializerMethodField()

    class Meta:
        model = LoanDecision
        fields = (
            "id",
            "decision",
            "confidence",
            "risk_score",
            "feature_importances",
            "shap_values",
            "counterfactual_results",
            "decision_waterfall",
            "model_version",
            "model_version_name",
            "quoted_rate",
            "reasoning",
            "created_at",
        )

    def get_quoted_rate(self, obj):
        """The rate the approval email quotes, so staff screens show the same figure.

        None unless approved, and None on list pages, which do not show it and
        would otherwise price every row.
        """
        view = self.context.get("view")
        if obj.decision != "approved" or getattr(view, "action", None) == "list":
            return None
        # Imported here: email_engine imports loan models at load time.
        from apps.email_engine.services.pricing import calculate_loan_pricing

        pricing = calculate_loan_pricing(obj.application)
        return {
            "interest_rate": pricing["interest_rate_number"],
            "comparison_rate": pricing["comparison_rate_number"],
            "comparison_benchmark": pricing["comparison_benchmark"],
        }

    def get_model_version(self, obj):
        """Return the model version ID as a string for backward compatibility."""
        return str(obj.model_version_id) if obj.model_version_id else None

    def get_model_version_name(self, obj):
        """Return a human-readable model version string."""
        if obj.model_version:
            return f"{obj.model_version.algorithm} v{obj.model_version.version}"
        return None


class CustomerLoanDecisionSerializer(serializers.ModelSerializer):
    denial_reasons = serializers.SerializerMethodField()
    reapplication_guidance = serializers.SerializerMethodField()
    counterfactuals = serializers.SerializerMethodField()
    adm_disclosure = serializers.SerializerMethodField()

    class Meta:
        model = LoanDecision
        fields = (
            "id",
            "decision",
            "created_at",
            "denial_reasons",
            "reapplication_guidance",
            "counterfactuals",
            "adm_disclosure",
        )

    def _payload(self, obj):
        # Memoize per-instance so the four method fields share one assembly.
        cached = getattr(obj, "_explanation_payload", None)
        if cached is None:
            from apps.ml_engine.services.decision_explanation import build_explanation_from_decision

            cached = build_explanation_from_decision(obj)
            obj._explanation_payload = cached
        return cached

    def get_denial_reasons(self, obj):
        return self._payload(obj)["denial_reasons"]

    def get_counterfactuals(self, obj):
        return self._payload(obj)["counterfactuals"]

    def get_reapplication_guidance(self, obj):
        return self._payload(obj)["reapplication_guidance"]

    def get_adm_disclosure(self, obj):
        return self._payload(obj)["adm_disclosure"]


class FraudCheckSerializer(serializers.ModelSerializer):
    class Meta:
        model = FraudCheck
        fields = (
            "id",
            "passed",
            "risk_score",
            "checks",
            "flagged_reasons",
            "created_at",
        )


class LoanApplicationSerializer(serializers.ModelSerializer):
    decision = LoanDecisionSerializer(read_only=True)
    applicant = UserSerializer(read_only=True)
    latest_fraud_check = serializers.SerializerMethodField()

    class Meta:
        model = LoanApplication
        fields = (
            "id",
            "applicant",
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
            "status",
            "notes",
            "conditions",
            "conditions_met",
            "consumer_objectives",
            "consumer_requirements",
            "financial_situation_notes",
            "created_at",
            "updated_at",
            "decision",
            "latest_fraud_check",
        )
        read_only_fields = (
            "id",
            "status",
            "created_at",
            "updated_at",
            "applicant",
            "consumer_objectives",
            "consumer_requirements",
            "financial_situation_notes",
        )

    def validate(self, attrs):
        instance = self.instance
        if instance is not None and instance.decision_inputs_frozen():
            frozen = {
                name: (
                    f"Cannot change a decision input once the application has been assessed "
                    f"(status '{instance.status}')."
                )
                for name, value in attrs.items()
                if name in LoanApplication.DECISION_INPUT_FIELDS and value != getattr(instance, name)
            }
            if frozen:
                raise serializers.ValidationError(frozen)
        return attrs

    def get_latest_fraud_check(self, obj):
        # Use .all() to hit the prefetch cache — .first() bypasses it and causes N+1
        fraud_checks = list(obj.fraud_checks.all()[:1]) if hasattr(obj, "fraud_checks") else []
        if not fraud_checks:
            return None
        return FraudCheckSerializer(fraud_checks[0]).data


class CustomerLoanApplicationSerializer(PIIMaskingMixin, serializers.ModelSerializer):
    decision = CustomerLoanDecisionSerializer(read_only=True)

    PII_MASKED_FIELDS = {
        "annual_income": mask_currency,
        "credit_score": mask_credit_score,
        "loan_amount": mask_currency,
        "monthly_expenses": mask_currency,
    }

    class Meta:
        model = LoanApplication
        fields = (
            "id",
            "annual_income",
            "credit_score",
            "loan_amount",
            "loan_term_months",
            "debt_to_income",
            "employment_length",
            "property_value",
            "deposit_amount",
            "monthly_expenses",
            "number_of_dependants",
            "employment_type",
            "purpose",
            "home_ownership",
            "has_cosigner",
            "has_hecs",
            "status",
            "notes",
            "conditions",
            "conditions_met",
            "consumer_objectives",
            "consumer_requirements",
            "financial_situation_notes",
            "created_at",
            "updated_at",
            "decision",
        )
        read_only_fields = ("id", "status", "created_at", "updated_at")


class WholeYearsField(serializers.IntegerField):
    """Accepts fractional years ("3.5") and stores whole completed years.

    Applicants naturally answer "time in current role" with a decimal; rounding
    down is the conservative reading for tenure thresholds.
    """

    def to_internal_value(self, data):
        try:
            data = int(Decimal(str(data)))  # truncates toward zero; negatives fail min_value
        except (InvalidOperation, ValueError, TypeError):
            self.fail("invalid")
        return super().to_internal_value(data)


class LoanApplicationCreateSerializer(serializers.ModelSerializer):
    employment_length = WholeYearsField(min_value=0)

    class Meta:
        model = LoanApplication
        fields = (
            "id",
            "annual_income",
            "credit_score",
            "loan_amount",
            "loan_term_months",
            "debt_to_income",
            "employment_length",
            "purpose",
            "home_ownership",
            "has_cosigner",
            "has_hecs",
            "has_bankruptcy",
            "state",
            "notes",
            "property_value",
            "deposit_amount",
            "monthly_expenses",
            "existing_credit_card_limit",
            "number_of_dependants",
            "employment_type",
            "applicant_type",
            "consumer_objectives",
            "consumer_requirements",
            "financial_situation_notes",
        )
        read_only_fields = ("id", "applicant")

    def validate(self, data):
        user = self.context["request"].user
        if user.role == "customer":
            try:
                profile = user.profile
            except CustomerProfile.DoesNotExist as err:
                raise serializers.ValidationError(
                    "You must complete your personal profile before submitting a loan application."
                ) from err
            if not profile.is_profile_complete:
                missing = profile.missing_profile_fields
                raise serializers.ValidationError(
                    {
                        "profile_incomplete": (
                            "Please complete your profile before applying. "
                            f"Missing fields: {', '.join(f.replace('_', ' ') for f in missing)}"
                        ),
                        "missing_fields": missing,
                    }
                )
        return data

    def create(self, validated_data):
        validated_data["applicant"] = self.context["request"].user
        return super().create(validated_data)


class LoanApplicationCustomerUpdateSerializer(serializers.ModelSerializer):
    """Customers can only update the notes field after submission."""

    class Meta:
        model = LoanApplication
        fields = ("id", "notes")
        read_only_fields = ("id",)


class AuditLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = ("id", "timestamp", "username", "action", "resource_type", "resource_id", "details", "ip_address")


class ComplaintSerializer(serializers.ModelSerializer):
    complainant_name = serializers.CharField(source="complainant.get_full_name", read_only=True)
    description = serializers.CharField(max_length=10000)

    class Meta:
        model = Complaint
        fields = (
            "id",
            "complainant",
            "complainant_name",
            "loan_application",
            "category",
            "status",
            "subject",
            "description",
            "resolution",
            "acknowledged_at",
            "resolved_at",
            "sla_deadline",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "complainant",
            "acknowledged_at",
            "sla_deadline",
            "created_at",
            "updated_at",
        )

    # IDR workflow state: set by staff (or by the server on create), never by
    # the complainant, so a complaint cannot be filed already closed.
    STAFF_MANAGED_FIELDS = ("status", "resolution", "resolved_at")

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        if request is None or not is_staff_role(request.user):
            for name in self.STAFF_MANAGED_FIELDS:
                fields[name].read_only = True
        return fields

    def validate_loan_application(self, value):
        if value is None:
            return value
        request = self.context["request"]
        user = request.user
        if is_staff_role(user):
            return value
        if value.applicant_id != user.id:
            raise serializers.ValidationError("You can only file complaints on your own applications.")
        return value

    def create(self, validated_data):
        now = timezone.now()
        request = self.context["request"]
        user = request.user
        loan_app = validated_data.get("loan_application")

        validated_data["complainant"] = user
        validated_data["acknowledged_at"] = now

        # ASIC RG 271: 21 days for credit-related, 30 days for standard
        category = validated_data.get("category", "other")
        sla_days = 21 if category == "decision" else 30
        validated_data["sla_deadline"] = now + timedelta(days=sla_days)

        instance = super().create(validated_data)

        on_behalf_of_id = None
        if loan_app and loan_app.applicant_id != user.id:
            on_behalf_of_id = loan_app.applicant_id

        AuditLog.objects.create(
            user=user,
            action="complaint_filed",
            resource_type="Complaint",
            resource_id=str(instance.id),
            details={
                "category": category,
                "loan_application_id": str(loan_app.id) if loan_app else None,
                "on_behalf_of_id": on_behalf_of_id,
            },
            ip_address=client_ip(request),
        )

        return instance


class DecisionReviewSerializer(serializers.ModelSerializer):
    reason = serializers.CharField(max_length=4000)

    class Meta:
        model = DecisionReview
        fields = (
            "id",
            "application",
            "reason",
            "status",
            "resolution_note",
            "outcome_decision",
            "requested_at",
            "resolved_at",
        )
        read_only_fields = (
            "id",
            "status",
            "resolution_note",
            "outcome_decision",
            "requested_at",
            "resolved_at",
        )

    def validate(self, attrs):
        request = self.context["request"]
        user = request.user
        application = attrs["application"]
        if self.instance is None:
            # Ownership check is create-only; updates are officer-driven and bypass this
            if application.applicant_id != user.id:
                raise serializers.ValidationError("You can only request a review of your own application.")
        if application.status != "denied":
            raise serializers.ValidationError("Reviews can only be requested on declined applications.")
        open_states = (DecisionReview.Status.REQUESTED, DecisionReview.Status.UNDER_REVIEW)
        if application.decision_reviews.filter(status__in=open_states).exists():
            raise serializers.ValidationError("A review is already in progress for this application.")
        return attrs

    def create(self, validated_data):
        request = self.context["request"]
        validated_data["requested_by"] = request.user
        validated_data["sla_deadline"] = timezone.now() + timedelta(days=21)
        instance = super().create(validated_data)
        AuditLog.objects.create(
            user=request.user,
            action="decision_review_requested",
            resource_type="DecisionReview",
            resource_id=str(instance.id),
            details={"application_id": str(instance.application_id)},
            ip_address=client_ip(request),
        )
        return instance
