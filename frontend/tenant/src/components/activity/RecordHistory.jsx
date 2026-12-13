/**
 * History card for one client or loan: everything that happened to it, who
 * did it and when. <RecordHistory member={id} /> or <RecordHistory loan={id} />
 */
import { useCallback, useEffect, useState } from "react";
import { History, Loader2 } from "lucide-react";
import ActivityService from "@/services/api/ActivityService";
import ActivityTimeline from "@/components/activity/ActivityTimeline";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

export default function RecordHistory({ member, loan, title = "History" }) {
  const [items, setItems] = useState(null);
  const [next, setNext] = useState(null);
  const [page, setPage] = useState(1);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState(false);

  const load = useCallback(async (p) => {
    const data = await ActivityService.list({ ...(member ? { member } : { loan }), page: p, page_size: 15 });
    return data;
  }, [member, loan]);

  useEffect(() => {
    if (!member && !loan) return;
    setItems(null);
    setError(false);
    load(1).then((data) => { setItems(data.results); setNext(data.next); setPage(1); })
      .catch(() => { setItems([]); setError(true); });
  }, [load, member, loan]);

  const more = async () => {
    setLoadingMore(true);
    try {
      const data = await load(page + 1);
      setItems((prev) => [...prev, ...data.results]);
      setNext(data.next);
      setPage((p) => p + 1);
    } finally {
      setLoadingMore(false);
    }
  };

  return (
    <Card className="border border-border shadow-sm overflow-hidden">
      <div className="flex items-center gap-3 px-6 pt-5 pb-3 border-b border-border">
        <History className="h-5 w-5 text-brand-primary" />
        <div>
          <h3 className="text-base font-semibold text-foreground leading-tight">{title}</h3>
          <p className="text-xs text-muted-foreground">Every change and event, who made it and when</p>
        </div>
      </div>
      {items === null ? (
        <div className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>
      ) : (
        <>
          <ActivityTimeline items={items} showArea={false}
            empty={error ? "Couldn't load the history." : "Nothing recorded yet. Changes from today on appear here."} />
          {next && (
            <div className="border-t border-border p-3 text-center">
              <Button variant="outline" size="sm" onClick={more} disabled={loadingMore}>
                {loadingMore && <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" />}Show older
              </Button>
            </div>
          )}
        </>
      )}
    </Card>
  );
}
