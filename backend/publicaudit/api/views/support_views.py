"""
/api/v1/admin-support/ — the admin portal's Support desk (super-admin only).
See publicaudit.services.support for what each action does.
"""
import ipaddress
import logging

from django.core.cache import cache
from django.utils import timezone
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from publicaudit.services import ip_ban, support
from publicaudit.utils import log_admin_action

logger = logging.getLogger("security.support")


def _who(request):
    return getattr(request.user, "email", "") or str(request.user.pk)


def _log(request, detail, obj=None, **meta):
    try:
        log_admin_action(user=request.user, action="update", request=request, content_object=obj,
                         metadata={"action_detail": detail, **meta})
    except Exception:
        logger.exception("[Support] audit log failed for %s", detail)


# ── People ───────────────────────────────────────────────────────────────────

class SupportUserLookupView(APIView):
    """GET ?q=<email or phone> → matching accounts across all tenants."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({"success": True, "data": support.lookup(request.query_params.get("q", ""))})


class SupportUserActionView(APIView):
    """
    POST /support/users/<id>/<action>/
      unlock              — clear lockouts, their lockout bans, app PIN lock
      clear-codes         — reset the per-hour code caps
      resend-credentials  — new password by email + SMS (staff), unlocks first
      reset-link          — one-use link to copy; body {"send_email": true} also emails it
    """
    permission_classes = [IsAdminUser]
    ACTIONS = {"unlock", "clear-codes", "resend-credentials", "reset-link"}

    def post(self, request, user_id, action):
        if action not in self.ACTIONS:
            return Response({"success": False, "message": "Unknown action."}, status=404)
        user = support.get_user(user_id)
        if user is None:
            return Response({"success": False, "message": "Account not found."}, status=404)
        try:
            if action == "unlock":
                data = support.unlock(user)
                parts = []
                if data["attempts_cleared"]:
                    parts.append("lockout cleared")
                if data["unbanned_ips"]:
                    parts.append(f"unbanned {', '.join(data['unbanned_ips'])}")
                if data["pin_lock_cleared"]:
                    parts.append("app PIN lock cleared")
                message = ("Unlocked — " + ", ".join(parts) + ".") if parts else "Nothing was blocking this account."
            elif action == "clear-codes":
                data = support.clear_codes(user)
                message = "Code limits cleared — they can request a new code now."
            elif action == "resend-credentials":
                data = support.resend_credentials(user)
                channels = " and ".join(c for c, ok in (("email", data["email_sent"]), ("SMS", data["sms_sent"])) if ok)
                if not channels:
                    _log(request, "support_resend_credentials", user, schema=user.tenant_schema, **_safe(data))
                    return Response({"success": False, "data": _safe(data),
                                     "message": "Password was reset, but neither email nor SMS could be sent."},
                                    status=502)
                message = f"New login sent by {channels}."
            else:
                data = support.reset_link(user, send_email=bool(request.data.get("send_email")))
                message = "Reset link emailed and ready to copy." if data["emailed"] else "Reset link ready to copy."
        except support.SupportError as exc:
            return Response({"success": False, "message": str(exc)}, status=400)
        except Exception:
            logger.exception("[Support] %s failed for user %s", action, user.pk)
            return Response({"success": False, "message": "That didn't work — check the server logs."}, status=500)

        _log(request, f"support_{action.replace('-', '_')}", user, schema=user.tenant_schema, **_safe(data))
        return Response({"success": True, "message": message, "data": data})


def _safe(data):
    """Audit metadata without the reset link itself (it's a live credential)."""
    return {k: v for k, v in data.items() if k != "reset_url"}


# ── Lockouts ─────────────────────────────────────────────────────────────────

class SupportLockoutListView(APIView):
    """GET → failed-login rows from the last 24h (locked first)."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({"success": True, "data": support.lockouts()})


class SupportLockoutClearView(APIView):
    """DELETE /support/lockouts/<id>/ → clear one username+IP lockout."""
    permission_classes = [IsAdminUser]

    def delete(self, request, attempt_id):
        n = support.clear_attempt(attempt_id)
        _log(request, "support_clear_lockout", attempt_id=attempt_id)
        return Response({"success": bool(n), "message": "Lockout cleared." if n else "Already cleared."})


# ── Banned IPs ───────────────────────────────────────────────────────────────

def _valid_ip(value):
    try:
        return str(ipaddress.ip_address((value or "").strip()))
    except ValueError:
        return None


class SupportBanListView(APIView):
    """
    GET  ?expired=1     → bans (active only unless expired=1)
    POST {ip, days, note} → ban by hand (days 0 = permanent)
    """
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({"success": True,
                         "data": support.bans(include_expired=request.query_params.get("expired") == "1")})

    def post(self, request):
        ip = _valid_ip(request.data.get("ip"))
        if not ip:
            return Response({"success": False, "message": "Enter a valid IP address."}, status=400)
        if ip_ban.is_protected(ip):
            return Response({"success": False, "message": "That IP is on the never-ban list (or private)."}, status=400)
        try:
            days = int(request.data.get("days", 3))
        except (TypeError, ValueError):
            days = 3
        note = (request.data.get("note") or "").strip()
        placed = ip_ban.ban(ip, "manual", f"by {_who(request)}: {note}"[:2000], days=max(days, 0) or None)
        _log(request, "support_ban_ip", ip=ip, days=days, note=note)
        return Response({"success": placed, "message": f"{ip} banned." if placed else f"{ip} is already banned."})


class SupportBanDetailView(APIView):
    """DELETE /support/bans/<ip>/ → unban."""
    permission_classes = [IsAdminUser]

    def delete(self, request, ip):
        ip = _valid_ip(ip)
        if not ip:
            return Response({"success": False, "message": "Invalid IP."}, status=400)
        removed = ip_ban.unban(ip)
        _log(request, "support_unban_ip", ip=ip)
        return Response({"success": removed, "message": f"{ip} unbanned." if removed else f"{ip} wasn't banned."})


# ── Never-ban list ───────────────────────────────────────────────────────────

class SupportAllowListView(APIView):
    """GET → entries; POST {network, note} → add (also lifts any current ban on it)."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        from publicaudit.models import AllowedIP
        return Response({"success": True, "data": list(
            AllowedIP.objects.values("id", "network", "note", "created_by", "created_at"))})

    def post(self, request):
        from publicaudit.models import AllowedIP, BannedIP
        raw = (request.data.get("network") or "").strip()
        try:
            net = ipaddress.ip_network(raw, strict=False)
        except ValueError:
            return Response({"success": False, "message": "Enter an IP (e.g. 102.203.209.31) or range (41.90.0.0/16)."},
                            status=400)
        if net.num_addresses > 65536:
            return Response({"success": False, "message": "That range is too wide — use /16 or smaller."}, status=400)
        network = str(net) if net.num_addresses > 1 else str(net.network_address)
        entry, created = AllowedIP.objects.get_or_create(
            network=network, defaults={"note": (request.data.get("note") or "")[:255], "created_by": _who(request)})
        cache.delete(ip_ban.ALLOWLIST_CACHE_KEY)
        lifted = []
        for b in BannedIP.objects.all().only("ip_address"):
            try:
                if ipaddress.ip_address(b.ip_address) in net and ip_ban.unban(b.ip_address):
                    lifted.append(b.ip_address)
            except ValueError:
                pass
        _log(request, "support_allow_ip", network=network, lifted=lifted)
        msg = f"{network} will never be auto-banned." if created else f"{network} is already on the list."
        if lifted:
            msg += f" Lifted ban on {', '.join(lifted)}."
        return Response({"success": True, "message": msg, "data": {"id": entry.pk}})


class SupportAllowDetailView(APIView):
    permission_classes = [IsAdminUser]

    def delete(self, request, entry_id):
        from publicaudit.models import AllowedIP
        entry = AllowedIP.objects.filter(pk=entry_id).first()
        if not entry:
            return Response({"success": False, "message": "Not found."}, status=404)
        network = entry.network
        entry.delete()
        cache.delete(ip_ban.ALLOWLIST_CACHE_KEY)
        _log(request, "support_disallow_ip", network=network)
        return Response({"success": True, "message": f"{network} removed from the never-ban list."})


# ── Alerts ───────────────────────────────────────────────────────────────────

class SupportAlertListView(APIView):
    """GET ?open=1&event=… → newest 200 alerts."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        from publicaudit.models import BannedIP, SecurityAlert
        qs = SecurityAlert.objects.all()
        if request.query_params.get("open") == "1":
            qs = qs.filter(resolved_at__isnull=True)
        if request.query_params.get("event"):
            qs = qs.filter(event=request.query_params["event"])
        rows = list(qs[:200].values("id", "event", "detail", "ip", "username", "suppressed",
                                    "created_at", "resolved_at", "resolved_by"))
        banned = set(ip_ban_active(BannedIP, {r["ip"] for r in rows if r["ip"]}))
        for r in rows:
            r["ip_banned"] = r["ip"] in banned
        counts = {
            "open": SecurityAlert.objects.filter(resolved_at__isnull=True, suppressed=False).count(),
            "last_24h": SecurityAlert.objects.filter(created_at__gte=timezone.now() - timezone.timedelta(hours=24)).count(),
        }
        return Response({"success": True, "data": rows, "counts": counts})


def ip_ban_active(BannedIP, ips):
    from django.db.models import Q
    if not ips:
        return []
    return BannedIP.objects.filter(ip_address__in=ips).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())).values_list("ip_address", flat=True)


class SupportAlertResolveView(APIView):
    """POST /support/alerts/resolve/ {ids: [...]} or {all: true} → mark handled."""
    permission_classes = [IsAdminUser]

    def post(self, request):
        from publicaudit.models import SecurityAlert
        qs = SecurityAlert.objects.filter(resolved_at__isnull=True)
        if not request.data.get("all"):
            qs = qs.filter(pk__in=request.data.get("ids") or [])
        n = qs.update(resolved_at=timezone.now(), resolved_by=_who(request))
        return Response({"success": True, "message": f"{n} alert{'s' if n != 1 else ''} marked handled."})


# ── Delivery log ─────────────────────────────────────────────────────────────

class SupportDeliveryListView(APIView):
    """GET ?q=&channel=sms|email&status=&schema=&offset= → every email/SMS sent, newest first."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        p = request.query_params
        try:
            offset = max(int(p.get("offset", 0)), 0)
        except ValueError:
            offset = 0
        data = support.deliveries(q=p.get("q", ""), channel=p.get("channel", ""), status=p.get("status", ""),
                                  schema=p.get("schema", ""), offset=offset)
        return Response({"success": True, **data})


class SupportTestSendView(APIView):
    """
    POST /admin-support/test-sms/   {phone, schema?}  — schema sends through that tenant's sender
    POST /admin-support/test-email/ {email}
    """
    permission_classes = [IsAdminUser]

    def post(self, request, channel):
        if channel == "sms":
            phone = (request.data.get("phone") or "").strip()
            if len("".join(c for c in phone if c.isdigit())) < 9:
                return Response({"success": False, "message": "Enter the full phone number, e.g. +256770646521."},
                                status=400)
            schema = (request.data.get("schema") or "").strip()
            if schema:
                from clients.models import Client
                if not Client.objects.filter(schema_name=schema).exclude(schema_name="public").exists():
                    return Response({"success": False, "message": "Unknown organisation."}, status=400)
            result = support.send_test_sms(phone, schema)
            target = phone
        elif channel == "email":
            email = (request.data.get("email") or "").strip()
            if "@" not in email:
                return Response({"success": False, "message": "Enter an email address."}, status=400)
            result = support.send_test_email(email)
            target = email
        else:
            return Response({"success": False, "message": "Unknown channel."}, status=404)

        _log(request, f"support_test_{channel}", target=target, ok=result["ok"], error=result["error"])
        if result["ok"]:
            msg = (f"Test {'SMS' if channel == 'sms' else 'email'} accepted by the provider. "
                   "Ask them to confirm it arrived — the provider can't tell us.")
        else:
            msg = f"Not sent: {result['error']}"
        return Response({"success": result["ok"], "message": msg, "data": result}, status=200 if result["ok"] else 502)
