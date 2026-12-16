from django.conf import settings

PLATFORM_NAME = settings.PLATFORM_NAME

TEMPLATE_MAP = {

    # ✅ Self-serve signup — email address verification
    "email_verification": {
        "scope": "shared",
        "email_template": "shared/emails/email_verification.html",
        "sms_template": None,
        "default_subject": f"Verify your email — {PLATFORM_NAME}"
    },

    # ✅ Existing welcome flow (if no verification needed)
    "member_registration": {
        "scope": "tenant",
        "email_template": "tenants/emails/member_registration.html",
        "sms_template": "tenants/sms/member_registration.txt",
        "default_subject": "Welcome to your account"
    },

    # ✅ Verify a new phone/email before it replaces the login identity
    "contact_change_otp": {
        "scope": "tenant",
        "email_template": "tenants/emails/contact_change_otp.html",
        "sms_template": "tenants/sms/contact_change_otp.txt",
        "default_subject": "Your verification code"
    },

    # Staff account credentials — sent when a staff member is created
    # (staff.api.serializers.add_staff_serializer.StaffAddSerializer) and
    # again on a manual reset (staff.api.views.resend_credentials). Delivery
    # mechanism for account access, not a courtesy notification — see
    # _NON_CONFIGURABLE_EVENTS in dispatcher.py.
    "staff_credentials": {
        "scope": "tenant",
        "email_template": "tenants/emails/staff_credentials.html",
        "sms_template": None,
        "default_subject": f"Your {PLATFORM_NAME} Staff Account Credentials"
    },

    # A business_admin set/updated the monthly collection target — sent to
    # every active loan officer so they know their new number without
    # having to check the Targets page themselves. Triggered from
    # staff.api.views.collection_target_views.CollectionTargetView.post().
    "collection_target_set": {
        "scope": "tenant",
        "email_template": "tenants/emails/collection_target_set.html",
        "sms_template": "tenants/sms/collection_target_set.txt",
        "default_subject": "Your collection target has been updated"
    },

    # Automated month-end wrap-up — sent to each loan officer on the 1st of
    # the new month, summarizing the month that just closed. See
    # staff.tasks.collection_month_end_summary.
    "collection_month_end_summary": {
        "scope": "tenant",
        "email_template": "tenants/emails/collection_month_end_summary.html",
        "sms_template": "tenants/sms/collection_month_end_summary.txt",
        "default_subject": "Your monthly collection performance summary"
    },

    # Staff "Send new password" for an already-active client
    # (members.api.views.resend_credentials).
    "member_credentials_resent": {
        "scope": "tenant",
        "email_template": "tenants/emails/member_credentials_resent.html",
        "sms_template": "tenants/sms/member_credentials_resent.txt",
        "default_subject": "Your new login password"
    },

    # Mobile app self-service password reset (phone-based OTP) — see
    # accounts.services.password_reset_service.PasswordResetService.
    # Code a client enters to trust a phone for app PIN sign-in (first PIN,
    # new phone, forgot PIN). See accounts.services.pin_login_service.
    "pin_login_otp": {
        "scope": "tenant",
        "email_template": "tenants/emails/pin_login_otp.html",
        "sms_template": "tenants/sms/pin_login_otp.txt",
        "default_subject": "Your app sign-in code"
    },

    "password_reset_otp": {
        "scope": "tenant",
        "email_template": "tenants/emails/password_reset_otp.html",
        "sms_template": "tenants/sms/password_reset_otp.txt",
        "default_subject": "Your password reset code"
    },

    # Second-factor code for the web/admin portal login (super-admin +
    # tenant staff roles other than "member") — triggered from either
    # schema, see accounts.services.login_otp_service.LoginOTPService.
    "login_otp": {
        "scope": "shared",
        # Sent in a tenant's schema it goes to that lender's staff/clients, so
        # it carries the lender's branding (notifications.services.branding).
        "tenant_branded": True,
        "email_template": "shared/emails/login_otp.html",
        "sms_template": "shared/sms/login_otp.txt",
        "default_subject": "Your sign-in code"
    },

    # Code a staff member enters before a payout (M-Pesa B2C, bank, Kopo
    # Kopo) goes out. See loans.services.disbursement_otp.
    "disbursement_otp": {
        "scope": "shared",
        "tenant_branded": True,
        "email_template": "shared/emails/disbursement_otp.html",
        "sms_template": "shared/sms/disbursement_otp.txt",
        "default_subject": "Your payout confirmation code"
    },

    # To every other admin when someone becomes an admin. See staff.services.admin_alerts.
    "admin_added": {
        "scope": "shared",
        "tenant_branded": True,
        "email_template": "shared/emails/admin_added.html",
        "sms_template": "shared/sms/admin_added.txt",
        "default_subject": "A new admin was added to your account"
    },

    # ✅ Security alert — PIN was set or changed (e.g. via USSD)
    "pin_changed": {
        "scope": "tenant",
        "email_template": "tenants/emails/pin_changed.html",
        "sms_template": "tenants/sms/pin_changed.txt",
        "default_subject": "Your PIN has been changed"
    },

    # ✅ Member activation after verification
    "member_activation": {
        "scope": "tenant",
        "email_template": "tenants/emails/member_activation.html",
        "sms_template": "tenants/sms/member_activation.txt",
        "default_subject": "Your account has been activated!"
    },
    
 # ✅ client welcome
    "client_welcome": {
        "scope": "shared",
        "email_template": "shared/emails/client_welcome.html",
        "sms_template": "shared/sms/client_welcome.txt",
        "default_subject": f"Welcome to {PLATFORM_NAME}!"
    },



    # ✅ Loan approval
    "loan_approval": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_approval.html",
        "sms_template": "tenants/sms/loan_approval.txt",
        "default_subject": "Your loan has been approved!"
    },

     # ✅ Loan approval
    "loan_repayment_reminder_2days": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_repayment_reminder_2days.html",
        "sms_template": "tenants/sms/loan_repayment_reminder_2days.txt",
        "default_subject": "Your loan repayment is due in 2 days!"
    },

 # ✅ Loan approval
    "loan_repayment_reminder_today": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_repayment_reminder_today.html",
        "sms_template": "tenants/sms/loan_repayment_reminder_today.txt",
        "default_subject": "Your loan repayment is due today!"
    },


    # ✅ Loan disbursement confirmation
    "loan_missed_payment": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_missed_payment.html",
        "sms_template": "tenants/sms/loan_missed_payment.txt",
        "default_subject": "You have missed a loan payment"
    },

    "loan_guarantor_notice": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_guarantor_notice.html",
        "sms_template": "tenants/sms/loan_guarantor_notice.txt",
        "default_subject": "You are a guarantor on a loan"
    },

    "loan_guarantor_recovery": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_guarantor_recovery.html",
        "sms_template": "tenants/sms/loan_guarantor_recovery.txt",
        "default_subject": "Payment taken from your account for a loan you guaranteed"
    },

    "loan_guarantor_recovery_borrower": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_guarantor_recovery_borrower.html",
        "sms_template": "tenants/sms/loan_guarantor_recovery_borrower.txt",
        "default_subject": "Your guarantor has paid toward your loan"
    },

    "loan_disbursement": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_disbursement.html",
        "sms_template": "tenants/sms/loan_disbursement.txt",
        "default_subject": "Your loan has been disbursed!"
    },

    # Top-up paid out: sent instead of loan_disbursement
    "loan_topup": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_disbursement.html",
        "sms_template": "tenants/sms/loan_topup.txt",
        "default_subject": "Your loan top-up has been disbursed"
    },

    # ✅ Loan repayment reminder
    "loan_repayment_reminder": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_repayment_reminder.html",
        "sms_template": "tenants/sms/loan_repayment_reminder.txt",
        "default_subject": "Loan repayment reminder"
    },

    # ✅ Loan due date overdue alert
    "loan_overdue": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_overdue.html",
        "sms_template": "tenants/sms/loan_overdue.txt",
        "default_subject": "Your loan is overdue"
    },
 
    "mini_statement": {
        "scope": "tenant",
        "email_template": "tenants/emails/mini_statement.html",
        "sms_template": "tenants/sms/mini_statement.txt",
        "default_subject": "Mini Statement"
    },

    # Loan Calculator → "Email" (loans/api/views/loan_calculator.py). Email only.
    "loan_quote": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_quote.html",
        "default_subject": "Your loan quotation"
    },



# --------------------------------------------------------------------------------------------#
    #SYSTEM ALERTS
    
    # ✅ Shared notifications like system downtime
    "system_downtime": {
        "scope": "shared",
        "email_template": "shared/emails/system_downtime.html",
        "sms_template": "shared/sms/system_downtime.txt",
        "default_subject": "Planned system maintenance"
    },

    # ✅ Shared marketing campaigns
    "marketing_campaign": {
        "scope": "shared",
        "email_template": "shared/emails/marketing_campaign.html",
        "sms_template": "shared/sms/marketing_campaign.txt",
        "default_subject": "Exclusive offer just for you!"
    },
     "payment_received": {
        "scope": "shared",
        "email_template": "shared/emails/payment_received.html",
        "sms_template": "shared/sms/payment_received.txt",
        "default_subject": "Payment received – thank you!"
     },
     # A part payment on a billing invoice: what was received, paid so far, balance.
     "invoice_part_paid": {
        "scope": "shared",
        "email_template": "shared/emails/invoice_part_paid.html",
        "sms_template": "shared/sms/invoice_part_paid.txt",
        "default_subject": "Part payment received – balance due"
     },
     # Platform-admin alerts — recipient is the platform owner, not a tenant.
     "admin_payment_alert": {
        "scope": "shared",
        "email_template": "shared/emails/admin_payment_alert.html",
        "sms_template": "shared/sms/admin_payment_alert.txt",
        "default_subject": "Payment received"
     },
     "admin_trial_signup_alert": {
        "scope": "shared",
        "email_template": "shared/emails/admin_trial_signup_alert.html",
        "sms_template": "shared/sms/admin_trial_signup_alert.txt",
        "default_subject": "New trial signup"
     },
    "billing_reminder": {
        "scope": "shared",
        "email_template": "shared/emails/billing_reminder.html",
        "sms_template": "shared/sms/billing_reminder.txt",
        "default_subject": "Billing reminder – action required"
    },
    "trial_expiring_soon": {
        "scope": "shared",
        "email_template": "shared/emails/trial_expiring_soon.html",
        "sms_template": "shared/sms/trial_expiring_soon.txt",
        "default_subject": f"Your {PLATFORM_NAME} trial expires in 2 days"
    },
    "platform_sms_limit_warning": {
        "scope": "shared",
        "email_template": "shared/emails/platform_sms_limit_warning.html",
        "sms_template": "shared/sms/platform_sms_limit_warning.txt",
        "default_subject": "Your SMS allowance is almost used up"
    },
    "platform_sms_limit_reached": {
        "scope": "shared",
        "email_template": "shared/emails/platform_sms_limit_reached.html",
        "sms_template": "shared/sms/platform_sms_limit_reached.txt",
        "default_subject": "SMS limit reached: your client messages are paused"
    },
    "trial_expired": {
        "scope": "shared",
        "email_template": "shared/emails/trial_expired.html",
        "sms_template": "shared/sms/trial_expired.txt",
        "default_subject": f"Your {PLATFORM_NAME} trial has ended"
    },
    "account_suspended": {
        "scope": "shared",
        "email_template": "shared/emails/account_suspended.html",
        "sms_template": "shared/sms/account_suspended.txt",
        "default_subject": f"Your {PLATFORM_NAME} workspace has been paused"
    },
    "account_reactivated": {
        "scope": "shared",
        "email_template": "shared/emails/account_reactivated.html",
        "sms_template": "shared/sms/account_reactivated.txt",
        "default_subject": f"Your {PLATFORM_NAME} account has been reactivated"
    },
    "payment_overdue": {
        "scope": "shared",
        "email_template": "shared/emails/payment_overdue.html",
        "sms_template": "shared/sms/payment_overdue.txt",
        "default_subject": "Payment overdue — action required"
    },
    # Monthly billing messages 2 and 3 (1 is billing_reminder). Separate
    # keys from payment_overdue so its seeded admin-portal copy (which
    # overrides the file templates) doesn't apply to them.
    "payment_due_today": {
        "scope": "shared",
        "email_template": "shared/emails/payment_due_today.html",
        "sms_template": "shared/sms/payment_due_today.txt",
        "default_subject": f"Friendly reminder: your {PLATFORM_NAME} payment is due today"
    },
    "payment_final_reminder": {
        "scope": "shared",
        "email_template": "shared/emails/payment_final_reminder.html",
        "sms_template": "shared/sms/payment_final_reminder.txt",
        "default_subject": f"Last reminder: keep your {PLATFORM_NAME} workspace running"
    },
    "invoice_generated": {
        "scope": "shared",
        "email_template": "shared/emails/invoice_notification.html",
        "sms_template": "shared/sms/invoice_notification.txt",
        "default_subject": "Your latest invoice is ready"
    },

    # ✅ Penalty applied to overdue loan installment
    "loan_penalty_applied": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_penalty_applied.html",
        "sms_template": "tenants/sms/loan_penalty_applied.txt",
        "default_subject": "Penalty applied to your loan"
    },

    # ✅ Loan rolled over into a new restructured loan
    "loan_rollover_created": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_rollover_created.html",
        "sms_template": "tenants/sms/loan_rollover_created.txt",
        "default_subject": "Your loan has been restructured"
    },

    # ✅ Partial repayment received — balance + next due date
    "loan_repayment_received": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_repayment_received.html",
        "sms_template": "tenants/sms/loan_repayment_received.txt",
        "default_subject": "Payment received"
    },

    # ✅ Loan fully repaid and closed
    "loan_fully_repaid": {
        "scope": "tenant",
        "email_template": "tenants/emails/loan_fully_repaid.html",
        "sms_template": "tenants/sms/loan_fully_repaid.txt",
        "default_subject": "Your loan is fully repaid – congratulations!"
    },
}
