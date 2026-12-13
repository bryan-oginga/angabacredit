import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/hooks/auth/useAuth";
import InAppNotificationsService from "@/services/api/InAppNotificationsService";

const POLL_INTERVAL_MS = 45000;

/**
 * REST-polling notification hook — not a WebSocket client. The backend's
 * Channels consumer (notifications/websocket/consumers.py) already exists
 * and could push in real time, but this frontend has no WS client
 * infrastructure at all today; polling reuses the same axios pattern every
 * other service in this app already follows. Revisit if true real-time
 * push is ever needed.
 */
export function useNotifications() {
  const { isAuthenticated } = useAuth();
  const [unreadCount, setUnreadCount] = useState(0);
  const [notifications, setNotifications] = useState([]);
  const [loading, setLoading] = useState(false);
  const pollRef = useRef(null);

  const refetchCount = useCallback(async () => {
    // A tab in the background doesn't poll; the count catches up when it's shown again.
    if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
    try {
      const count = await InAppNotificationsService.unreadCount();
      setUnreadCount(count);
    } catch {
      // Silent — a failed poll shouldn't surface an error state for a
      // background count refresh.
    }
  }, []);

  const fetchList = useCallback(async () => {
    setLoading(true);
    try {
      const res = await InAppNotificationsService.list({ page_size: 20 });
      setNotifications(Array.isArray(res) ? res : res.results || []);
    } catch {
      // Leave existing list in place on failure.
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!isAuthenticated) return;
    refetchCount();
    pollRef.current = setInterval(refetchCount, POLL_INTERVAL_MS);
    document.addEventListener("visibilitychange", refetchCount);
    return () => {
      clearInterval(pollRef.current);
      document.removeEventListener("visibilitychange", refetchCount);
    };
  }, [isAuthenticated, refetchCount]);

  const markRead = useCallback(async (id) => {
    await InAppNotificationsService.markRead(id);
    setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
    refetchCount();
  }, [refetchCount]);

  const markAllRead = useCallback(async () => {
    await InAppNotificationsService.markAllRead();
    setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
    setUnreadCount(0);
  }, []);

  const dismiss = useCallback(async (id) => {
    await InAppNotificationsService.dismiss(id);
    setNotifications((prev) => prev.filter((n) => n.id !== id));
    refetchCount();
  }, [refetchCount]);

  const dismissAll = useCallback(async () => {
    await InAppNotificationsService.dismissAll();
    setNotifications([]);
    setUnreadCount(0);
  }, []);

  return {
    unreadCount, notifications, loading,
    fetchList, refetchCount, markRead, markAllRead, dismiss, dismissAll,
  };
}
