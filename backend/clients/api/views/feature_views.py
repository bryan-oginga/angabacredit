"""
Per-client feature switches (admin panel → Clients → a client → Features).

  GET    /api/v1/clients/<id>/features/   each switchable feature: on the plan?, override, in effect?
  PATCH  /api/v1/clients/<id>/features/   {key, enabled, until?, note?}  — override the plan
                                          {key, enabled: null}            — back to the plan

An override sits on top of the client's plan until its "until" date (blank =
until removed); plan changes keep it. Switching full accounting on also
switches on the client's books, rebuilt from their history.
"""
from datetime import date

from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models.client import Client
from publicaudit.utils import log_admin_action
from subscriptions.preset_service import (
    SWITCHABLE_FEATURES, active_overrides, apply_plan_feature_preset, prepare_for_features,
)
from subscriptions.presets import get_preset


def _state(client):
    plan = get_preset(client.plan_slug or "")["features"]
    active = active_overrides(client)
    out = []
    for key, label in SWITCHABLE_FEATURES.items():
        on_plan = plan.get(key, True) if plan else True
        o = (client.feature_overrides or {}).get(key)
        out.append({
            "key": key, "label": label, "on_plan": bool(on_plan),
            "override": o if key in active else None,
            "enabled": active.get(key, bool(on_plan)),
        })
    return {"plan_slug": client.plan_slug, "features": out}


class ClientFeaturesView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request, id):
        client = Client.objects.filter(pk=id).first()
        if client is None:
            return Response({"message": "Client not found."}, status=404)
        return Response(_state(client))

    def patch(self, request, id):
        client = Client.objects.filter(pk=id).first()
        if client is None:
            return Response({"message": "Client not found."}, status=404)
        if not client.schema_name:
            return Response({"message": "This client has no workspace yet."}, status=400)

        key = request.data.get("key")
        if key not in SWITCHABLE_FEATURES:
            return Response({"message": "Unknown feature."}, status=400)
        enabled = request.data.get("enabled")
        until = request.data.get("until") or None
        if until:
            try:
                if date.fromisoformat(until) < date.today():
                    return Response({"message": "The end date is in the past."}, status=400)
            except ValueError:
                return Response({"message": "Use YYYY-MM-DD for the end date."}, status=400)

        overrides = dict(client.feature_overrides or {})
        previous = overrides.get(key)
        if enabled is None:
            overrides.pop(key, None)
        else:
            overrides[key] = {"enabled": bool(enabled), "until": until,
                              "note": (request.data.get("note") or "")[:200],
                              "set_by": request.user.email, "set_on": date.today().isoformat()}
        client.feature_overrides = overrides
        client.save(update_fields=["feature_overrides"])

        features = apply_plan_feature_preset(client)["features"]
        notes = prepare_for_features(client, {key: features.get(key)}, replay_books=True) if features.get(key) else []

        log_admin_action(
            user=request.user, action="update", request=request, content_object=client,
            metadata={"field": f"feature:{key}", "organization_name": client.organization_name,
                      "previous": previous, "new": overrides.get(key), "notes": notes},
        )
        return Response({**_state(client), "notes": notes})
