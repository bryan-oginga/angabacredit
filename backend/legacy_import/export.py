"""
Full data export: everything a lender has in LendPoint, as one ZIP of CSV
files (every column of every record, UTF-8 with BOM so Excel opens it
cleanly), plus — optionally — every uploaded file. The institution owns its
data; this is what they get on request and on exit.

    build_export(fileobj, include_files=False)      → writes the ZIP, returns a summary

Columns are the models' own fields, so new fields are exported automatically.
Foreign keys come out as ids, with a readable reference column next to the
important ones (loan_ref, membership_number…). Passwords, PIN hashes and
other credentials are never exported.
"""
import csv
import io
import json
import logging
import zipfile
from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal

from django.db import models
from django.utils import timezone

logger = logging.getLogger("legacy_import.export")

# Never exported, on any model.
SECRET_FIELDS = {"password", "pin_hash", "pin_salt", "pin_attempts", "pin_locked_until", "otp_secret",
                 "api_key", "api_secret", "consumer_key", "consumer_secret", "passkey", "security_credential",
                 "initiator_password", "token", "secret"}

README = """LendPoint data export
=====================

Created: {created}
Organisation: {schema}

One CSV per kind of record, with every field. Money is in your currency,
dates are ISO (YYYY-MM-DD), times are UTC. Ids link the files together:
loans.applicant_id = clients.id, schedules.loan_id = loans.id, and so on.

{files}
Files{with_files}
"""


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    if isinstance(value, datetime):
        return value.astimezone(dt_timezone.utc).isoformat() if timezone.is_aware(value) else value.isoformat()
    if isinstance(value, (date, Decimal)):
        return str(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _columns(model):
    cols = []
    for f in model._meta.concrete_fields:
        if f.name in SECRET_FIELDS or any(s in f.name for s in ("password", "secret", "pin_hash")):
            continue
        cols.append(f)
    return cols


def _write_csv(zf, name, model, queryset, extra=None):
    """extra: {column: callable(obj)} appended after the model's own columns."""
    extra = extra or {}
    cols = _columns(model)
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf)
    w.writerow([f.attname if isinstance(f, models.ForeignKey) else f.name for f in cols] + list(extra))
    n = 0
    for obj in queryset.iterator(chunk_size=2000):
        row = []
        for f in cols:
            value = getattr(obj, f.attname)
            if isinstance(f, models.FileField):
                value = value.name if value else ""
            row.append(_cell(value))
        for fn in extra.values():
            try:
                row.append(_cell(fn(obj)))
            except Exception:
                row.append("")
        w.writerow(row)
        n += 1
    zf.writestr(name, buf.getvalue())
    return n


def _tables():
    """(file name, model, queryset, extra columns) — every tenant record worth keeping."""
    from django.apps import apps

    def get(label):
        try:
            return apps.get_model(label)
        except LookupError:
            return None

    Member = get("members.Member")
    TenantUser = get("tenant_accounts.TenantUser")
    out = [
        ("clients.csv", Member, Member.objects.select_related("tenant_user"), {
            "first_name": lambda m: m.tenant_user.first_name, "middle_name": lambda m: m.tenant_user.middle_name,
            "last_name": lambda m: m.tenant_user.last_name, "phone_number": lambda m: m.tenant_user.phone_number,
            "email": lambda m: m.tenant_user.email, "branch_id": lambda m: m.tenant_user.branch_id,
        }),
        ("staff.csv", TenantUser, TenantUser.objects.exclude(role="member"), {}),
    ]
    by_loan = {"loan_ref": lambda o: o.loan.application_ref if o.loan_id else ""}
    by_member = {"membership_number": lambda o: o.member.membership_number if o.member_id else ""}
    specs = [
        ("client_employment.csv", "members.EmploymentInfo", {}),
        ("client_next_of_kin.csv", "members.MemberNextOfKin", {}),
        ("client_guarantors.csv", "members.MemberGuarantor", {}),
        ("client_collateral.csv", "members.MemberCollateral", by_member),
        ("client_collateral_photos.csv", "members.CollateralPhoto", {}),
        ("loan_products.csv", "loans.LoanProduct", {}),
        ("penalty_rules.csv", "loans.PenaltyRule", {}),
        ("loans.csv", "loans.LoanApplication", {
            "membership_number": lambda l: l.applicant.membership_number,
            "client_name": lambda l: l.applicant.full_name,
            "product_name": lambda l: l.loan_product.name}),
        ("schedules.csv", "loans.LoanRepaymentSchedule", by_loan),
        ("loan_guarantors.csv", "loans.LoanGuarantor", {
            "loan_ref": lambda g: g.loan_application.application_ref if g.loan_application_id else ""}),
        ("collateral.csv", "loans.LoanCollateral", by_loan),
        ("collateral_types.csv", "loans.CollateralType", {}),
        ("notes.csv", "loans.LoanNote", {**by_loan, **by_member}),
        ("documents.csv", "loans.LoanDocument", {**by_loan, **by_member,
                                                 "file_in_export": lambda d: f"files/documents/{d.pk}-{d.original_name}"}),
        ("loan_audit_log.csv", "loans.LoanAuditLog", by_loan),
        ("rollovers.csv", "loans.LoanRollover", {}),
        ("ledger.csv", "finance.GeneralLedger", {
            "loan_ref": lambda e: e.loan_application.application_ref if e.loan_application_id else "",
            "membership_number": lambda e: e.member.membership_number if e.member_id else ""}),
        ("mpesa_c2b.csv", "finance.MpesaC2BTransaction", {}),
        ("mpesa_b2c.csv", "finance.MpesaB2CTransaction", {}),
        ("mpesa_stk.csv", "finance.MpesaSTKTransaction", {}),
        ("accounts_chart.csv", "finance.Account", {}),
        ("journal_entries.csv", "finance.JournalEntry", {}),
        ("journal_lines.csv", "finance.JournalLine", {}),
        ("expenses.csv", "expenses.Expense", {}),
        ("branches.csv", "branch.Branch", {}),
        ("migration_source_records.csv", "legacy_import.SourceRecord", {}),
        ("migration_audit_archive.csv", "legacy_import.ImportedAuditEntry", {}),
    ]
    for name, label, extra in specs:
        model = get(label)
        if model is not None:
            out.append((name, model, model.objects.all(), extra))
    return out


def _uploaded_files():
    """(path in the ZIP, FieldFile) for every uploaded file on clients, guarantors and documents."""
    from django.apps import apps
    for model_label, folder in (("loans.LoanDocument", "documents"), ("members.Member", "clients"),
                                ("members.MemberGuarantor", "client_guarantors"),
                                ("loans.LoanGuarantor", "loan_guarantors"),
                                ("members.CollateralPhoto", "collateral_photos")):
        model = apps.get_model(model_label)
        file_fields = [f for f in model._meta.concrete_fields if isinstance(f, models.FileField)]
        for obj in model.objects.all().iterator(chunk_size=500):
            for f in file_fields:
                ff = getattr(obj, f.name)
                if not ff:
                    continue
                if model_label == "loans.LoanDocument":
                    path = f"files/documents/{obj.pk}-{obj.original_name or ff.name.rsplit('/', 1)[-1]}"
                else:
                    path = f"files/{folder}/{obj.pk}-{f.name}-{ff.name.rsplit('/', 1)[-1]}"
                yield path, ff


def build_export(fileobj, *, include_files=False):
    from django.db import connection
    summary = {"tables": {}, "files": 0, "missing_files": []}
    with zipfile.ZipFile(fileobj, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, model, qs, extra in _tables():
            try:
                summary["tables"][name] = _write_csv(zf, name, model, qs, extra)
            except Exception as exc:          # a broken optional table must not lose the rest
                logger.exception("[Export] %s failed", name)
                summary["tables"][name] = f"error: {exc}"
        if include_files:
            for path, ff in _uploaded_files():
                try:
                    ff.open("rb")
                    zf.writestr(path, ff.read())
                    ff.close()
                    summary["files"] += 1
                except Exception:
                    summary["missing_files"].append(path)
        listing = "\n".join(f"  {name:<34} {count} rows" for name, count in summary["tables"].items())
        zf.writestr("README.txt", README.format(
            created=timezone.now().isoformat(timespec="seconds"), schema=connection.schema_name, files=listing,
            with_files=(f": {summary['files']} included under files/"
                        + (f", {len(summary['missing_files'])} could not be read" if summary["missing_files"] else ""))
            if include_files else ": not included (ask for an export with files)"))
    return summary
