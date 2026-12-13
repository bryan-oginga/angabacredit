from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from commissions.api.views import _signup_link, own_summary
from commissions.models import Commission, CommissionPayout, EarnerType
from members.models import Member
from portal.api.views.mixins import MemberResolveMixin


class MemberCommissionsView(MemberResolveMixin, APIView):
    """
    GET /api/v1/portal/commissions/ — the signed-in client's referral earnings:
    totals, the clients they referred (and whether each has earned yet), their
    commissions and payments, and their personal sign-up link. Web portal and app.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        member, err = self.resolve_member(request)
        if err:
            return err

        qs = Commission.objects.filter(earner_type=EarnerType.CLIENT, member=member)
        payouts = CommissionPayout.objects.filter(earner_type=EarnerType.CLIENT, member=member)
        code = member.membership_number if member.is_activated else None
        data = own_summary(qs, payouts, link=_signup_link(code), code=code, earner_type=EarnerType.CLIENT)

        earned_for = {
            m: Commission.Status.REVERSED if st == Commission.Status.REVERSED else ("counted" if not amount else st)
            for m, st, amount in qs.filter(kind=Commission.Kind.REFERRAL)
            .values_list("referred_member_id", "status", "amount")
        }
        data["referred"] = [
            {
                "name": m.full_name,
                "joined_at": m.created_at,
                "is_activated": m.is_activated,
                # earned | counted (toward a referral target) | cancelled | waiting
                "commission": (
                    "cancelled" if earned_for.get(m.pk) == Commission.Status.REVERSED
                    else "counted" if earned_for.get(m.pk) == "counted"
                    else "earned" if m.pk in earned_for else "waiting"
                ),
            }
            for m in Member.objects.filter(referred_by=member).select_related("tenant_user").order_by("-created_at")[:200]
        ]
        return Response(data)
