"""
/api/v1/shareholders/   The owners: share register, dividends and payouts.

  Staff: shareholders.view (read) / change (register) / approve (declare dividends) / pay (payouts)
    GET               summary/
    GET               options/
    GET/PUT           settings/
    GET/POST          holders/?status=&q=&date=        POST may carry initial_shares, price_per_share, method
    GET/PATCH/DELETE  holders/<id>/                    GET includes their statement; DELETE only with no history
    POST              holders/<id>/exit/               {undo?}
    POST              holders/<id>/transactions/       {kind: issue|transfer|buyback, date, shares, …}
    POST              holders/<id>/portal/             {action: give|reset|revoke}  login on shareholders.<domain>
    GET               transactions/                    the register's history
    DELETE            transactions/<id>/               undo a mistaken entry (reverses its journal)
    GET               profit/?start=&end=              net profit in the books for a period (a hint)
    GET/POST          declarations/
    GET/PATCH         declarations/<id>/               with allocations; PATCH drafts only (recalculates)
    POST              declarations/<id>/approve|cancel/
    GET               payouts/due/?date=&all=
    GET/POST          payouts/                         {pay_date, include_not_due}
    GET               payouts/<id>/                    with payments
    GET               payouts/<id>/export/             CSV payment list
    POST              payouts/<id>/pay|cancel/         pay: {method, pay_date, reference}
    DELETE            payments/<id>/                   take someone off a draft payout

  A shareholder signed in on shareholders.<domain> (role "investor")
    GET               me/
"""
import csv
from datetime import date

from django.db.models import Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from shareholders import services as svc
from shareholders.api.serializers import (
    DividendAllocationSerializer, DividendDeclarationSerializer, DividendPaymentSerializer, DividendPayoutSerializer,
    ShareholderSerializer, ShareSettingsSerializer, ShareTransactionInputSerializer,
)
from shareholders.models import (
    DividendAllocation, DividendDeclaration, DividendPayment, DividendPayout, Frequency, PayMethod, Shareholder,
    ShareSettings, ShareTransaction, total_shares,
)
from settings.utils import tenant_currency_code as _cur
from tenant_accounts.permissions.base import can


def perms(GET="view", POST=None, PATCH=None, PUT=None, DELETE=None):
    table = {"GET": GET, "POST": POST, "PATCH": PATCH, "PUT": PUT, "DELETE": DELETE}

    def get_permissions(self):
        method = "GET" if self.request.method in ("HEAD", "OPTIONS") else self.request.method
        return [IsAuthenticated(), can("shareholders", table.get(method) or "view")()]
    return get_permissions


def _err(msg, code=400):
    return Response({"detail": str(msg)}, status=code)


def _log(action, summary, obj_type, obj_id, label=""):
    from tenantaudit.activity import log_event
    log_event("finance", action, summary, object_type=obj_type, object_id=obj_id, object_label=label)


def _date(value, default=None):
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return default


def _holdings(day=None):
    qs = ShareTransaction.objects.all()
    if day:
        qs = qs.filter(date__lte=day)
    return dict(qs.values("shareholder").annotate(s=Sum("shares")).values_list("shareholder", "s"))


def _owed_map():
    alloc = dict(DividendAllocation.objects.filter(declaration__status="approved").values("shareholder")
                 .annotate(s=Sum("amount")).values_list("shareholder", "s"))
    paid = dict(DividendPayment.objects.filter(payout__status="paid").values("shareholder")
                .annotate(s=Sum("amount")).values_list("shareholder", "s"))
    return {k: alloc.get(k, 0) - paid.get(k, 0) for k in set(alloc) | set(paid)}


def _list_context(day=None):
    held = _holdings(day)
    return {"held": {k: int(v or 0) for k, v in held.items()}, "total": int(sum(v or 0 for v in held.values())),
            "owed": _owed_map()}


HOLDER_QS = Shareholder.objects.select_related("user__user")


# ─── Overview ────────────────────────────────────────────────────────────────

class SummaryView(APIView):
    get_permissions = perms()

    def get(self, request):
        today = timezone.localdate()
        s = ShareSettings.get()
        ctx = _list_context()
        owed = ctx["owed"]
        due_now = svc.due(today)
        by_freq = []
        for value, label in Frequency.choices:
            hs = Shareholder.objects.filter(status="active", payout_frequency=value)
            by_freq.append({"frequency": value, "label": label, "count": hs.count(),
                            "owed": str(sum((owed.get(h.pk, 0) for h in hs), 0))})
        return Response({
            "today": today,
            "total_shares": ctx["total"],
            "holders": Shareholder.objects.filter(status="active").count(),
            "par_value": str(s.par_value),
            "authorised_shares": s.authorised_shares,
            "min_purchase": s.min_purchase,
            "paid_in_capital": str((ShareTransaction.objects.filter(kind="issue").aggregate(s=Sum("amount"))["s"] or 0)
                                   - (ShareTransaction.objects.filter(kind="buyback").aggregate(s=Sum("amount"))["s"] or 0)),
            "issued_capital": str(svc.q(s.par_value * ctx["total"])),
            "owed_total": str(sum(owed.values(), 0)),
            "due_now": {"count": len(due_now), "amount": str(sum((o for _, o in due_now), 0))},
            "by_frequency": by_freq,
            "drafts": {"declarations": DividendDeclaration.objects.filter(status="draft").count(),
                       "payouts": DividendPayout.objects.filter(status="draft").count()},
            "declared_this_year": str(DividendDeclaration.objects.filter(
                status="approved", record_date__year=today.year).aggregate(s=Sum("total_amount"))["s"] or 0),
            "paid_this_year": str(DividendPayout.objects.filter(
                status="paid", pay_date__year=today.year).aggregate(s=Sum("total_amount"))["s"] or 0),
            "top_holders": [{"id": h.pk, "name": h.name, "shares": ctx["held"].get(h.pk, 0),
                             "percent": f"{ctx['held'].get(h.pk, 0) * 100 / ctx['total']:.2f}" if ctx["total"] else "0"}
                            for h in sorted(Shareholder.objects.all(), key=lambda h: -ctx["held"].get(h.pk, 0))[:8]
                            if ctx["held"].get(h.pk, 0) > 0],
        })


class OptionsView(APIView):
    get_permissions = perms()

    def get(self, request):
        return Response({
            "frequencies": [{"value": v, "label": l} for v, l in Frequency.choices],
            "methods": [{"value": v, "label": l} for v, l in PayMethod.choices],
            "kinds": [{"value": v, "label": l} for v, l in Shareholder.Kind.choices],
            "holders": [{"id": h.pk, "name": h.name, "holder_no": h.holder_no, "status": h.status}
                        for h in Shareholder.objects.all()],
            "settings": ShareSettingsSerializer(ShareSettings.get()).data,
            "next_number": Shareholder.next_number(),
        })


class SettingsView(APIView):
    get_permissions = perms(PUT="change")

    def get(self, request):
        return Response(ShareSettingsSerializer(ShareSettings.get()).data)

    def put(self, request):
        ser = ShareSettingsSerializer(ShareSettings.get(), data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        _log("share_settings", "Changed the share settings", "ShareSettings", 1)
        return Response(ser.data)


# ─── Register ────────────────────────────────────────────────────────────────

class HolderListView(APIView):
    get_permissions = perms(POST="change")

    def get(self, request):
        p = request.query_params
        qs = HOLDER_QS.all()
        if p.get("status") in Shareholder.Status.values:
            qs = qs.filter(status=p["status"])
        if p.get("q"):
            t = p["q"].strip()
            qs = qs.filter(Q(name__icontains=t) | Q(holder_no__icontains=t) | Q(phone__icontains=t) |
                           Q(email__icontains=t) | Q(id_number__icontains=t))
        return Response(ShareholderSerializer(qs, many=True, context=_list_context(_date(p.get("date")))).data)

    def post(self, request):
        ser = ShareholderSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        if not d.get("holder_no"):
            d["holder_no"] = Shareholder.next_number()
        elif Shareholder.objects.filter(holder_no=d["holder_no"]).exists():
            return _err(f"{d['holder_no']} is already taken.")
        d.setdefault("payout_frequency", ShareSettings.get().default_frequency)
        if not d.get("next_payout_date"):
            from shareholders.models import next_after
            d["next_payout_date"] = next_after(timezone.localdate(), d["payout_frequency"])
        initial = request.data.get("initial_shares")
        try:
            initial = int(initial or 0)
        except (TypeError, ValueError):
            return _err("Initial shares must be a whole number.")
        from django.db import transaction
        try:
            with transaction.atomic():
                h = ser.save(created_by=request.user)
                if initial > 0:
                    price = svc.q(request.data.get("price_per_share") or ShareSettings.get().par_value)
                    svc.issue(h, shares=initial, price=price, day=d["joined_on"],
                              method=request.data.get("method") or "bank",
                              certificate_no=request.data.get("certificate_no") or "", by=request.user,
                              note="Shares on joining")
        except svc.ShareError as exc:
            return _err(exc)
        _log("shareholder_add", f"Added the shareholder {h.name}" + (f" with {initial:,} shares" if initial else ""),
             "Shareholder", h.pk, h.name)
        return Response(ShareholderSerializer(h).data, status=status.HTTP_201_CREATED)


class HolderDetailView(APIView):
    get_permissions = perms(PATCH="change", DELETE="change")

    def get(self, request, pk):
        h = HOLDER_QS.filter(pk=pk).first()
        if h is None:
            return _err("Not found.", 404)
        return Response({**ShareholderSerializer(h).data, "statement": svc.statement(h)})

    def patch(self, request, pk):
        h = HOLDER_QS.filter(pk=pk).first()
        if h is None:
            return _err("Not found.", 404)
        ser = ShareholderSerializer(h, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        h = ser.save()
        if h.user_id and (h.user.email != h.email or h.user.phone_number != h.phone) and h.email and h.phone:
            tu = h.user
            tu.email, tu.phone_number = h.email, h.phone
            try:
                tu.save()
            except Exception as exc:
                return _err(f"Saved, but their login's contact details couldn't be changed: {exc}")
        _log("shareholder_edit", f"Changed {h.name}'s details", "Shareholder", h.pk, h.name)
        return Response(ShareholderSerializer(h).data)

    def delete(self, request, pk):
        h = HOLDER_QS.filter(pk=pk).first()
        if h is None:
            return _err("Not found.", 404)
        if h.transactions.exists() or h.allocations.exists():
            return _err("They have share or dividend history. Mark them as no longer a shareholder instead.")
        svc.revoke_portal_access(h)
        name = h.name
        h.delete()
        _log("shareholder_delete", f"Deleted the shareholder {name}", "Shareholder", pk, name)
        return Response(status=status.HTTP_204_NO_CONTENT)


class HolderExitView(APIView):
    get_permissions = perms(POST="change")

    def post(self, request, pk):
        h = HOLDER_QS.filter(pk=pk).first()
        if h is None:
            return _err("Not found.", 404)
        if request.data.get("undo"):
            h.status = Shareholder.Status.ACTIVE
        else:
            if h.shares_on(None) > 0:
                return _err("They still hold shares. Transfer them or buy them back first.")
            if h.owed() > 0:
                return _err("They're still owed dividends. Pay them first.")
            h.status = Shareholder.Status.EXITED
            svc.revoke_portal_access(h)
        h.save(update_fields=["status", "updated_at"])
        _log("shareholder_status", f"{h.name}: {h.get_status_display().lower()}", "Shareholder", h.pk, h.name)
        return Response(ShareholderSerializer(HOLDER_QS.get(pk=pk)).data)


class HolderTransactionView(APIView):
    get_permissions = perms(POST="change")

    def post(self, request, pk):
        h = HOLDER_QS.filter(pk=pk).first()
        if h is None:
            return _err("Not found.", 404)
        ser = ShareTransactionInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        kw = dict(day=d["date"], reference=d["reference"], note=d["note"], by=request.user)
        try:
            if d["kind"] == "issue":
                price = d["price_per_share"] if "price_per_share" in request.data else ShareSettings.get().par_value
                svc.issue(h, shares=d["shares"], price=price, method=d["method"],
                          certificate_no=d["certificate_no"], **kw)
                summary = f"Issued {d['shares']:,} shares to {h.name}"
            elif d["kind"] == "buyback":
                svc.buyback(h, shares=d["shares"], price=d["price_per_share"], method=d["method"], **kw)
                summary = f"Bought back {d['shares']:,} shares from {h.name}"
            else:
                to = d.get("to_shareholder")
                if to is None:
                    return _err("Pick who the shares go to.")
                svc.transfer(h, to, shares=d["shares"], price=d["price_per_share"],
                             certificate_no=d["certificate_no"], **kw)
                summary = f"Transferred {d['shares']:,} shares from {h.name} to {to.name}"
        except svc.ShareError as exc:
            return _err(exc)
        _log("share_" + d["kind"], summary, "Shareholder", h.pk, h.name)
        return Response({**ShareholderSerializer(h).data, "statement": svc.statement(h)},
                        status=status.HTTP_201_CREATED)


class HolderPortalView(APIView):
    get_permissions = perms(POST="change")

    def post(self, request, pk):
        h = HOLDER_QS.filter(pk=pk).first()
        if h is None:
            return _err("Not found.", 404)
        action = request.data.get("action")
        try:
            if action == "give":
                sent = svc.give_portal_access(h)
                msg = f"{h.name} can now log in at {sent['login_url']}."
            elif action == "reset":
                sent = svc.reset_portal_password(h)
                msg = f"New password sent to {h.name}."
            elif action == "revoke":
                svc.revoke_portal_access(h)
                sent, msg = {}, f"{h.name} can no longer log in."
            else:
                return _err("Unknown action.")
        except svc.ShareError as exc:
            return _err(exc)
        _log("shareholder_portal_" + action, msg, "Shareholder", h.pk, h.name)
        if sent and not (sent.get("email_sent") or sent.get("sms_sent")):
            msg += " The login couldn't be sent by email or SMS: use Reset password to try again."
        return Response({"detail": msg, **sent, "holder": ShareholderSerializer(HOLDER_QS.get(pk=pk)).data})


class TransactionListView(APIView):
    get_permissions = perms()

    def get(self, request):
        qs = ShareTransaction.objects.select_related("shareholder", "counterparty", "created_by")[:1000]
        return Response([{
            "id": t.pk, "date": t.date, "kind": t.kind, "kind_display": t.get_kind_display(),
            "shareholder": t.shareholder_id, "shareholder_name": t.shareholder.name, "shares": t.shares,
            "price_per_share": str(t.price_per_share), "amount": str(t.amount), "method": t.method,
            "counterparty_name": t.counterparty.name if t.counterparty_id else "", "certificate_no": t.certificate_no,
            "reference": t.reference, "note": t.note,
            "created_by_name": (f"{t.created_by.first_name} {t.created_by.last_name}".strip() if t.created_by else ""),
        } for t in qs])


class TransactionDetailView(APIView):
    get_permissions = perms(DELETE="change")

    def delete(self, request, pk):
        t = ShareTransaction.objects.select_related("shareholder", "transfer_pair").filter(pk=pk).first()
        if t is None:
            return _err("Not found.", 404)
        summary = f"Removed {t.get_kind_display().lower()} of {abs(t.shares):,} shares for {t.shareholder.name} on {t.date}"
        try:
            svc.undo(t, by=request.user)
        except svc.ShareError as exc:
            return _err(exc)
        _log("share_undo", summary, "Shareholder", t.shareholder_id, t.shareholder.name)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ─── Dividends ───────────────────────────────────────────────────────────────

class ProfitView(APIView):
    get_permissions = perms()

    def get(self, request):
        start, end = _date(request.query_params.get("start")), _date(request.query_params.get("end"))
        if not start or not end:
            return _err("Give start and end dates.")
        profit = svc.profit_for(start, end)
        return Response({"net_profit": str(profit) if profit is not None else None})


def _declaration_payload(d):
    return {**DividendDeclarationSerializer(d).data,
            "allocations": DividendAllocationSerializer(
                d.allocations.select_related("shareholder"), many=True).data}


class DeclarationListView(APIView):
    get_permissions = perms(POST="approve")

    def get(self, request):
        return Response(DividendDeclarationSerializer(
            DividendDeclaration.objects.select_related("created_by", "approved_by"), many=True).data)

    def post(self, request):
        ser = DividendDeclarationSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if not ser.validated_data.get("total_amount"):
            return _err("Give the amount to share out.")
        d = ser.save(created_by=request.user)
        svc.calculate(d)
        _log("dividend_draft", f"Started the dividend \"{d.title}\": {_cur()} {d.total_amount:,.2f}",
             "DividendDeclaration", d.pk, d.title)
        return Response(_declaration_payload(d), status=status.HTTP_201_CREATED)


class DeclarationDetailView(APIView):
    get_permissions = perms(PATCH="approve")

    def get(self, request, pk):
        d = DividendDeclaration.objects.filter(pk=pk).first()
        return Response(_declaration_payload(d)) if d else _err("Not found.", 404)

    def patch(self, request, pk):
        d = DividendDeclaration.objects.filter(pk=pk).first()
        if d is None:
            return _err("Not found.", 404)
        if d.status != "draft":
            return _err("Only a draft can be changed.")
        ser = DividendDeclarationSerializer(d, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        d = ser.save()
        svc.calculate(d)
        return Response(_declaration_payload(d))


class DeclarationActionView(APIView):
    get_permissions = perms(POST="approve")

    def post(self, request, pk, action):
        d = DividendDeclaration.objects.filter(pk=pk).first()
        if d is None:
            return _err("Not found.", 404)
        try:
            if action == "approve":
                d = svc.approve(d, by=request.user)
                summary = f"Approved the dividend \"{d.title}\": {_cur()} {d.total_amount:,.2f}"
            elif action == "cancel":
                d = svc.cancel_declaration(d, by=request.user)
                summary = f"Cancelled the dividend \"{d.title}\""
            elif action == "calculate":
                d = svc.calculate(d)
                summary = None
            else:
                return _err("Unknown action.", 404)
        except svc.ShareError as exc:
            return _err(exc)
        if summary:
            _log("dividend_" + action, summary, "DividendDeclaration", d.pk, d.title)
        return Response(_declaration_payload(DividendDeclaration.objects.get(pk=pk)))


# ─── Payouts ─────────────────────────────────────────────────────────────────

def _payout_payload(p):
    return {**DividendPayoutSerializer(p).data,
            "payments": DividendPaymentSerializer(p.payments.select_related("shareholder"), many=True).data}


class DueView(APIView):
    get_permissions = perms()

    def get(self, request):
        day = _date(request.query_params.get("date"), timezone.localdate())
        rows = svc.due(day, include_not_due=request.query_params.get("all") in ("1", "true"))
        return Response([{
            "shareholder": h.pk, "shareholder_name": h.name, "holder_no": h.holder_no, "owed": str(owed),
            "frequency": h.payout_frequency, "frequency_display": h.get_payout_frequency_display(),
            "next_payout_date": h.next_payout_date, "payment_method": h.payment_method,
            "payment_method_display": h.get_payment_method_display(),
        } for h, owed in rows])


class PayoutListView(APIView):
    get_permissions = perms(POST="pay")

    def get(self, request):
        return Response(DividendPayoutSerializer(
            DividendPayout.objects.select_related("created_by", "paid_by").prefetch_related("payments"),
            many=True).data)

    def post(self, request):
        day = _date(request.data.get("pay_date"))
        if day is None:
            return _err("Give the payment date.")
        try:
            p = svc.prepare_payout(day, include_not_due=bool(request.data.get("include_not_due")), by=request.user,
                                   notes=str(request.data.get("notes") or "")[:255])
        except svc.ShareError as exc:
            return _err(exc)
        _log("dividend_payout_prepare", f"Prepared a dividend payout for {day}: {_cur()} {p.total_amount:,.2f}",
             "DividendPayout", p.pk)
        return Response(_payout_payload(p), status=status.HTTP_201_CREATED)


class PayoutDetailView(APIView):
    get_permissions = perms()

    def get(self, request, pk):
        p = DividendPayout.objects.filter(pk=pk).first()
        return Response(_payout_payload(p)) if p else _err("Not found.", 404)


class PayoutExportView(APIView):
    get_permissions = perms()

    def get(self, request, pk):
        p = DividendPayout.objects.filter(pk=pk).first()
        if p is None:
            return _err("Not found.", 404)
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = f'attachment; filename="dividend-payout-{p.pay_date}.csv"'
        w = csv.writer(resp)
        w.writerow(["Holder no", "Name", "Frequency", "Pay by", "Pay to", f"Amount ({_cur()})"])
        for x in p.payments.select_related("shareholder"):
            w.writerow([x.shareholder.holder_no, x.shareholder.name, x.get_frequency_display(),
                        dict(PayMethod.choices).get(x.payment_method, x.payment_method), x.pay_to, x.amount])
        w.writerow(["", "TOTAL", "", "", "", p.total_amount])
        return resp


class PayoutActionView(APIView):
    get_permissions = perms(POST="pay")

    def post(self, request, pk, action):
        p = DividendPayout.objects.filter(pk=pk).first()
        if p is None:
            return _err("Not found.", 404)
        try:
            if action == "pay":
                method = request.data.get("method")
                if method not in PayMethod.values:
                    return _err("Say which account it was paid from.")
                day = _date(request.data.get("pay_date"), p.pay_date)
                p = svc.mark_paid(p, method=method, pay_date=day, reference=str(request.data.get("reference") or "")[:100],
                                  by=request.user)
                summary = f"Paid dividends of {_cur()} {p.total_amount:,.2f} on {p.pay_date}"
            elif action == "cancel":
                p = svc.cancel_payout(p)
                summary = f"Cancelled the dividend payout for {p.pay_date}"
            else:
                return _err("Unknown action.", 404)
        except svc.ShareError as exc:
            return _err(exc)
        _log("dividend_payout_" + action, summary, "DividendPayout", p.pk)
        return Response(_payout_payload(DividendPayout.objects.get(pk=pk)))


class PaymentDetailView(APIView):
    get_permissions = perms(DELETE="pay")

    def delete(self, request, pk):
        pay = DividendPayment.objects.filter(pk=pk).select_related("payout").first()
        if pay is None:
            return _err("Not found.", 404)
        try:
            p = svc.remove_payment(pay)
        except svc.ShareError as exc:
            return _err(exc)
        return Response(_payout_payload(p))


# ─── The shareholder's own ───────────────────────────────────────────────────

class IsShareholder(BasePermission):
    message = "This page is for shareholders."

    def has_permission(self, request, view):
        tu = getattr(request.user, "tenant_profile", None)
        return bool(tu and tu.role == "investor" and Shareholder.objects.filter(user=tu).exists())


class MeView(APIView):
    permission_classes = [IsAuthenticated, IsShareholder]

    def get(self, request):
        h = HOLDER_QS.get(user=request.user.tenant_profile)
        s = ShareSettings.get()
        return Response({
            "holder": {"id": h.pk, "holder_no": h.holder_no, "name": h.name, "kind": h.kind,
                       "kind_display": h.get_kind_display(), "phone": h.phone, "email": h.email,
                       "joined_on": h.joined_on, "status": h.status, "status_display": h.get_status_display(),
                       "payment_method_display": h.get_payment_method_display(),
                       "pay_to": svc._pay_to(h)[-60:] if h.payment_method != "bank" else
                       (f"{h.bank_name} ····{h.bank_account_no[-4:]}" if h.bank_account_no else h.bank_name)},
            "statement": svc.statement(h),
            "statement_note": s.statement_note,
        })
