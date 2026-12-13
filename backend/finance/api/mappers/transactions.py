def map_b2c_transaction(tx):
    return {
            "id": str(tx.id),
            "direction": "OUT",
            "channel": "MPESA",
            "flow": "B2C",
            "purpose": "DISBURSEMENT",

            "amount": tx.amount,
            "status": tx.status,

            "member_name": (

                tx.loan_application.applicant.full_name
                if tx.loan_application.applicant.full_name  
                else None
            ),
            
            "loan_reference": tx.loan_application.application_ref,

            "phone_number": tx.phone_number,
            "transaction_ref": tx.transaction_receipt or tx.transaction_id,

            "completed_at": tx.transaction_completed_at,
            "created_at": tx.created_at,
        }
    


def map_c2b_transaction(tx, member_name=None):
    # A C2B payment is only a loan repayment if it actually posted a
    # REPAYMENT entry to GeneralLedger — a payment that doesn't match an
    # active loan is left unallocated for manual staff reconciliation
    # (see integrations/views/c2b_callback.py), so it never gets a
    # GeneralLedger entry at all.
    # `is_repayment` is set by an Exists() annotation in the caller's
    # queryset to avoid an N+1 query per row; fall back to a live check
    # (e.g. when the mapper is called standalone, outside that queryset).
    is_repayment = getattr(tx, "is_repayment", None)
    if is_repayment is None:
        from finance.models.general_ledger import GeneralLedger
        is_repayment = tx.ledger_entries.filter(
            transaction_type=GeneralLedger.TransactionType.REPAYMENT
        ).exists()

    # `member_name` is looked up by the caller from the linked GeneralLedger
    # entry's `member` FK (the same source General Ledger itself reads) —
    # M-Pesa's raw C2B callback `first_name`/`last_name` fields are the
    # payer's own STK/paybill profile name, frequently blank, and unrelated
    # to which Member the payment was actually matched to. Falling back to
    # them here only for an unmatched (non-repayment) payment, where no
    # Member link exists at all yet.
    if member_name is None and not is_repayment:
        member_name = (
            tx.first_name + " " + tx.last_name
            if tx.first_name and tx.last_name
            else None
        )

    return {
            "id": str(tx.id),
            "direction": "IN",
            "channel": "MPESA",
            "flow": "C2B",
            "purpose": "REPAYMENT" if is_repayment else "UNALLOCATED",

            "amount": tx.trans_amount,
            "status": tx.status.upper(),

            "member_name": member_name,
            "loan_reference": tx.bill_ref_number,

            "phone_number": tx.msisdn,
            "transaction_ref": tx.trans_id,

            "completed_at": tx.trans_time,
            "created_at": tx.created_at,
        }