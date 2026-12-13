import logging

from communications.services.context_service import build_client_context

logger = logging.getLogger("communications")


def send_to_clients(event_key, clients, sent_by=None, extra_context=None):
    """
    Dispatch `event_key` to every client in `clients`, tagging the delivery
    log rows with `sent_by` so manual/campaign sends are distinguishable
    from system-triggered ones. One failure never blocks the rest of the
    batch — each send is independently wrapped.

    Returns {"total": N, "sent": N, "failed": N}.
    """
    from notifications.services.dispatcher import NotificationDispatcher

    extra_context = extra_context or {}
    total = 0
    failed = 0

    for client in clients:
        total += 1
        try:
            context = build_client_context(client)
            context.update(extra_context)
            NotificationDispatcher().trigger(
                event=event_key,
                recipient=client,
                context=context,
                push=False,
                sent_by=sent_by,
            )
        except Exception:
            failed += 1
            logger.exception("[Communications] Manual send failed for client %s (event=%s)", client.id, event_key)

    return {"total": total, "sent": total - failed, "failed": failed}
