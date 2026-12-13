from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models.client import Client
from refferal.api.serializers import ReferralStatsSerializer
from refferal.models import ReferralEarning
from refferal.services import REFERRAL_REWARD_AMOUNT


class ReferralStatsView(APIView):
    """
    GET /api/v1/referrals/stats/

    The current tenant (request.tenant) is itself the referrer — the
    referral program is organization-to-organization: a lender's staff
    refer other lenders to join the platform, not individual users.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        client = request.tenant

        referred = (
            Client.objects.filter(referred_by=client)
            .select_related("referral_earning")
            .order_by("-created_at")
        )
        total_referrals = referred.count()
        active_referrals = sum(1 for c in referred if hasattr(c, "referral_earning"))
        pending_count = total_referrals - active_referrals

        earnings = (
            ReferralEarning.objects.filter(referrer=client).aggregate(total=Sum("amount"))["total"]
            or Decimal("0.00")
        )
        available_earnings = (
            ReferralEarning.objects.filter(
                referrer=client, status=ReferralEarning.Status.AVAILABLE
            ).aggregate(total=Sum("amount"))["total"]
            or Decimal("0.00")
        )
        pending_earnings = REFERRAL_REWARD_AMOUNT * pending_count

        data = {
            "referral_code": client.referral_code,
            "referral_link": f"https://{settings.BASE_DOMAIN}/trial/registration?ref={client.referral_code}",
            "total_referrals": total_referrals,
            "active_referrals": active_referrals,
            "earnings": earnings,
            "available_earnings": available_earnings,
            "pending_earnings": pending_earnings,
            "recent_referrals": list(referred[:20]),
        }
        return Response(ReferralStatsSerializer(data).data)


class ReferralWithdrawView(APIView):
    """
    POST /api/v1/referrals/withdraw/

    Marks all AVAILABLE earnings as WITHDRAWAL_REQUESTED. No automated
    payout — a super-admin actions these manually (see refferal/admin.py)
    until a real payout integration exists.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        client = request.tenant
        available = ReferralEarning.objects.filter(
            referrer=client, status=ReferralEarning.Status.AVAILABLE
        )
        count = available.count()
        if not count:
            return Response({"detail": "No available earnings to withdraw."}, status=400)

        available.update(
            status=ReferralEarning.Status.WITHDRAWAL_REQUESTED,
            withdrawal_requested_at=timezone.now(),
        )
        return Response({"detail": f"Withdrawal requested for {count} referral reward(s)."})
