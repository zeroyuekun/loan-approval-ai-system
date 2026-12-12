# Loan Approval

An automated lending pipeline that scores a loan application, issues the decision email, and screens that email for bias, with human reviewers as the backstop.

## Language

### Decisions and runs

**Application**:
A customer's request for a loan, which carries one status at a time.
_Avoid_: Loan, request

**Decision**:
The approve-or-deny outcome on record for an **Application**.
_Avoid_: Verdict, result

**Run**:
One pass of the agent pipeline over an **Application**. The most recent one is the application's **Latest run**.
_Avoid_: Agent run (in prose), job, workflow

**Decision email**:
The email that tells the customer their **Decision**. It is bias-screened before it is sent.
_Avoid_: Notification, letter

### Human review

**Review case**:
An **Application** held for a human because its **Decision email** failed the bias screen. It is open when the application is in review and its **Latest run** is escalated.
_Avoid_: Escalation (as a noun for the case), queue item, ticket

**Escalate**:
To open a **Review case**: the **Decision email** is withheld and the **Application** goes to review.
_Avoid_: Flag, refer

**Claimed**:
A **Review case** a reviewer has acted on whose **Run** is resuming to apply the outcome.
_Avoid_: In progress, locked

**Under review**:
An **Application** with an open or **Claimed** **Review case**, or whose **Latest run** is still escalated. No **Decision email** is sent for it outside the review.
_Avoid_: Pending review, on hold

**Decision contest**:
A customer's challenge to a **Decision**, which an officer may uphold or overturn. It is separate from a **Review case**.
_Avoid_: Review, appeal (when meaning a review case)

**Referral**:
An underwriter's credit-policy hold on a **Decision**. It is separate from a **Review case**.
_Avoid_: Escalation
