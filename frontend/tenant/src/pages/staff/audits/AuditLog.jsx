import { useEffect, useState, useMemo } from 'react';
import { format } from 'date-fns';
import AuditService from '@/services/api/AuditService';
import { Card, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Alert, AlertDescription } from '@/components/ui/alert';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import {
  Loader2,
  Shield,
  User,
  Monitor,
  Smartphone,
  Tablet,
  Activity,
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Search,
} from 'lucide-react';
import { cn } from '@/lib/utils';

// Category / action labels: coloured text, no pill background.
const CATEGORY_TONE = {
  access:   'text-blue-700 dark:text-blue-300',
  member:   'text-brand-primary dark:text-brand-secondary',
  loan:     'text-amber-700 dark:text-amber-300',
  staff:    'text-teal-700 dark:text-teal-300',
  admin:    'text-cyan-700 dark:text-cyan-300',
  security: 'text-red-600 dark:text-red-400',
};

const actionTone = (action) => {
  const a = action?.toLowerCase() ?? '';
  if (['create', 'login', 'approve', 'activate'].includes(a)) return 'text-green-700 dark:text-green-400';
  if (['change', 'update'].includes(a)) return 'text-blue-700 dark:text-blue-300';
  if (['delete', 'logout', 'password_reset', 'permission_denied'].includes(a)) return 'text-red-600 dark:text-red-400';
  if (['reject', 'deactivate', 'disable', 'disburse', 'rollover'].includes(a)) return 'text-amber-700 dark:text-amber-300';
  return 'text-foreground';
};

const deviceIcon = (userAgent) => {
  const ua = (userAgent || '').toLowerCase();
  if (ua.includes('mobile') || ua.includes('android')) return <Smartphone className="h-4 w-4" />;
  if (ua.includes('tablet') || ua.includes('ipad')) return <Tablet className="h-4 w-4" />;
  return <Monitor className="h-4 w-4" />;
};

const deviceInfo = (userAgent) => {
  if (!userAgent) return { type: 'Unknown', browser: 'Unknown' };
  const ua = userAgent.toLowerCase();
  let type = 'Desktop';
  if (ua.includes('mobile') || ua.includes('android')) type = 'Mobile';
  else if (ua.includes('tablet') || ua.includes('ipad')) type = 'Tablet';
  let browser = 'Unknown';
  if (ua.includes('chrome')) browser = 'Chrome';
  else if (ua.includes('firefox')) browser = 'Firefox';
  else if (ua.includes('safari')) browser = 'Safari';
  else if (ua.includes('edge')) browser = 'Edge';
  return { type, browser };
};

function StatCard({ label, value, icon: Icon, accent = false }) {
  return (
    <Card className={cn(
      'border shadow-sm hover:shadow-md transition-shadow',
      accent ? 'bg-brand-primary border-brand-primary' : 'bg-card border-border'
    )}>
      <CardContent className="pt-4 pb-3.5">
        <div className="flex items-center gap-3 mb-2.5">
          <Icon className={cn('h-4 w-4 shrink-0', accent ? 'text-white/75' : 'text-brand-primary dark:text-brand-secondary')} />
          <p className={cn('text-xs font-semibold capitalize tracking-wide', accent ? 'text-white/60' : 'text-muted-foreground')}>
            {label}
          </p>
        </div>
        <p className={cn('text-2xl font-bold tracking-tight tabular-nums', accent ? 'text-white' : 'text-brand-primary dark:text-brand-secondary')}>
          {value}
        </p>
      </CardContent>
    </Card>
  );
}

export default function AuditLog() {
  const [logs, setLogs] = useState([]);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [searchTerm, setSearchTerm] = useState('');
  const [filterCategory, setFilterCategory] = useState('all');

  const perPage = 15;

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page]);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [logsRes, statsRes] = await Promise.all([
        AuditService.listAuditLogs({ page }),
        AuditService.getAuditStats().catch(() => null),
      ]);

      setLogs(logsRes.results || []);
      setTotalPages(Math.ceil((logsRes.count || 0) / perPage));
      if (statsRes) setStats(statsRes);
    } catch (err) {
      console.error('Failed to load audit logs:', err);
      setError('Failed to load audit logs. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const filteredLogs = useMemo(() => {
    const q = searchTerm.toLowerCase();
    return logs.filter((log) => {
      const matchesSearch = q === '' ||
        log.user_full_name?.toLowerCase().includes(q) ||
        log.action_display?.toLowerCase().includes(q) ||
        log.ip_address?.includes(searchTerm);
      const matchesCategory = filterCategory === 'all' || log.category === filterCategory;
      return matchesSearch && matchesCategory;
    });
  }, [logs, searchTerm, filterCategory]);

  if (loading && logs.length === 0) {
    return (
      <div className="flex flex-col justify-center items-center min-h-screen bg-background">
        <Loader2 className="animate-spin h-8 w-8 text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading request log...</span>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background p-6">
      <div className="max-w-7xl mx-auto space-y-6">
        {/* Header */}
        <div>
          <h1 className="text-2xl font-bold text-brand-primary dark:text-brand-secondary tracking-tight">Request Log</h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            Every request to your workspace: who made it, from which device and IP, and when
          </p>
        </div>

        {error && (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {/* Stats */}
        {stats && (
          <div className="grid gap-4 grid-cols-2 md:grid-cols-4">
            <StatCard label="Total Events" value={stats.total_logs?.toLocaleString() || 0} icon={Activity} accent />
            <StatCard label="Active Users" value={stats.unique_users || 0} icon={User} />
            <StatCard label="Logins Today" value={stats.total_logins || 0} icon={Shield} />
            <StatCard label="Failed Attempts" value={stats.failed_attempts || 0} icon={AlertCircle} />
          </div>
        )}

        {/* Search + filter */}
        <Card className="border-border shadow-sm">
          <CardContent className="p-4">
            <div className="flex flex-col sm:flex-row gap-3">
              <div className="relative flex-1">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
                <Input
                  placeholder="Search by user, action, or IP address..."
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  className="pl-10 h-10"
                />
              </div>
              <select
                value={filterCategory}
                onChange={(e) => setFilterCategory(e.target.value)}
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                aria-label="Category"
              >
                <option value="all">All categories</option>
                <option value="access">Authentication</option>
                <option value="member">Client</option>
                <option value="loan">Loan</option>
                <option value="staff">Staff</option>
                <option value="admin">Admin</option>
                <option value="system">System</option>
                <option value="security">Security</option>
              </select>
            </div>
          </CardContent>
        </Card>

        {/* Table */}
        <Card className="border-border shadow-sm overflow-hidden">
          <CardContent className="p-0">
            {filteredLogs.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-12">
                <Activity className="h-10 w-10 text-brand-primary dark:text-brand-secondary mb-4" />
                <p className="text-sm text-muted-foreground">
                  {searchTerm || filterCategory !== 'all'
                    ? 'No requests match your filters'
                    : 'Requests will appear here as staff use the system'}
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow className="bg-brand-primary hover:bg-brand-primary border-b-0 [&>th]:text-white [&>th]:font-semibold [&>th]:capitalize [&>th]:tracking-wide">
                      <TableHead className="text-xs px-4 py-3 pl-6 w-[190px]">Time</TableHead>
                      <TableHead className="text-xs px-4 py-3">User</TableHead>
                      <TableHead className="text-xs px-4 py-3 w-[130px]">Action</TableHead>
                      <TableHead className="text-xs px-4 py-3 w-[140px]">Category</TableHead>
                      <TableHead className="text-xs px-4 py-3 w-[180px]">Device</TableHead>
                      <TableHead className="text-xs px-4 py-3 pr-6 w-[150px]">IP Address</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {filteredLogs.map((log) => {
                      const device = deviceInfo(log.user_agent);
                      return (
                        <TableRow key={log.id} className="hover:bg-accent">
                          <TableCell className="px-4 py-3 pl-6 whitespace-nowrap">
                            <span className="text-sm text-foreground">
                              {log.created_at ? format(new Date(log.created_at), 'dd MMM yyyy') : '—'}
                            </span>
                            {log.created_at && (
                              <span className="ml-2 text-xs text-muted-foreground tabular-nums">
                                {format(new Date(log.created_at), 'HH:mm:ss')}
                              </span>
                            )}
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <div className="flex items-center gap-2.5">
                              <User className="h-4 w-4 shrink-0 text-brand-primary dark:text-brand-secondary" />
                              <div className="min-w-0">
                                <p className="text-sm font-medium text-foreground truncate">{log.user_full_name || 'System'}</p>
                                {log.user_role && <p className="text-xs text-muted-foreground">{log.user_role}</p>}
                              </div>
                            </div>
                          </TableCell>
                          <TableCell className={cn('px-4 py-3 text-sm font-medium', actionTone(log.action))}>
                            {log.action_display || log.action}
                          </TableCell>
                          <TableCell className={cn('px-4 py-3 text-sm font-medium', CATEGORY_TONE[log.category] || 'text-muted-foreground')}>
                            {log.category_display || log.category}
                          </TableCell>
                          <TableCell className="px-4 py-3">
                            <div className="flex items-center gap-2 text-sm text-foreground whitespace-nowrap">
                              <span className="text-muted-foreground">{deviceIcon(log.user_agent)}</span>
                              {device.type}
                              <span className="text-xs text-muted-foreground">· {device.browser}</span>
                            </div>
                          </TableCell>
                          <TableCell className="px-4 py-3 pr-6 font-mono text-xs text-muted-foreground">
                            {log.ip_address || '—'}
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </div>
            )}

            {totalPages > 1 && (
              <div className="flex items-center justify-between border-t border-border px-6 py-3">
                <p className="text-xs text-muted-foreground">Page {page} of {totalPages}</p>
                <div className="flex items-center gap-2">
                  <Button variant="outline" size="sm" className="h-8"
                    onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page === 1 || loading}>
                    <ChevronLeft className="h-4 w-4 mr-1" />Previous
                  </Button>
                  <Button variant="outline" size="sm" className="h-8"
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))} disabled={page === totalPages || loading}>
                    Next<ChevronRight className="h-4 w-4 ml-1" />
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
