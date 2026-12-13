import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";

/** Previous / Next footer for a server-paginated table (DRF PAGE_SIZE = 20). */
export default function TablePager({ page, count, pageSize = 20, onPageChange, loading = false, noun = "records", alwaysShow = false }) {
  const totalPages = Math.max(1, Math.ceil(count / pageSize));
  if (count === 0 || (!alwaysShow && count <= pageSize && page === 1)) return null;

  const from = count === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, count);

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 pt-4">
      <p className="text-xs text-muted-foreground">
        Showing {from.toLocaleString()}–{to.toLocaleString()} of {count.toLocaleString()} {noun}
      </p>
      <div className="flex items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          onClick={() => onPageChange(Math.max(1, page - 1))}
          disabled={page <= 1 || loading}
          className="h-8 hover:bg-brand-primary/10 hover:text-brand-primary"
        >
          <ChevronLeft className="h-4 w-4 mr-1" />
          Previous
        </Button>
        <span className="text-xs text-muted-foreground px-2">
          Page {page} of {totalPages}
        </span>
        <Button
          variant="outline"
          size="sm"
          onClick={() => onPageChange(Math.min(totalPages, page + 1))}
          disabled={page >= totalPages || loading}
          className="h-8 hover:bg-brand-primary/10 hover:text-brand-primary"
        >
          Next
          <ChevronRight className="h-4 w-4 ml-1" />
        </Button>
      </div>
    </div>
  );
}
