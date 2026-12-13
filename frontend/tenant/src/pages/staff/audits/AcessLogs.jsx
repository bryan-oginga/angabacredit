import { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { 
  Calendar, 
  Filter, 
  Search, 
  RefreshCw,
  TrendingUp
} from 'lucide-react';
import ExportButtons from "@/components/common/ExportButtons";
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { InlineSpinner } from '@/components/ui/spinner';
import { cn } from '@/lib/utils';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Badge } from '@/components/ui/badge';
import AuditService from '@/services/api/AuditService';
import { format } from 'date-fns';

const AccessLogs = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [logs, setLogs] = useState([]);
  const [statistics, setStatistics] = useState(null);
  const [loading, setLoading] = useState(true);
  const [pagination, setPagination] = useState({
    count: 0,
    next: null,
    previous: null,
  });

  // Filter states
  const [searchTerm, setSearchTerm] = useState('');
  const [actionFilter, setActionFilter] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [currentPage, setCurrentPage] = useState(1);

  useEffect(() => {
    fetchLogs();
    fetchStatistics();
  }, [currentPage, actionFilter, startDate, endDate]);

  const fetchLogs = async () => {
    try {
      setLoading(true);
      const params = {
        page: currentPage,
        page_size: 20,
        search: searchTerm,
      };

      if (actionFilter) params.action = actionFilter;
      if (startDate) params.start_date = startDate;
      if (endDate) params.end_date = endDate;

      const response = await AuditService.getAccessLogs(params);
      setLogs(response.results || (Array.isArray(response) ? response : []));
      setPagination({
        count: response.count,
        next: response.next,
        previous: response.previous,
      });
    } catch (error) {
      console.error('Error fetching access logs:', error);
    } finally {
      setLoading(false);
    }
  };

  const fetchStatistics = async () => {
    try {
      const params = {};
      if (startDate) params.start_date = startDate;
      if (endDate) params.end_date = endDate;

      const stats = await AuditService.getAccessLogStatistics(params);
      setStatistics(stats);
    } catch (error) {
      console.error('Error fetching statistics:', error);
    }
  };

  const handleSearch = () => {
    setCurrentPage(1);
    fetchLogs();
  };

  const handleExport = async () => {
    try {
      const params = {};
      if (actionFilter) params.action = actionFilter;
      if (startDate) params.start_date = startDate;
      if (endDate) params.end_date = endDate;

      const blob = await AuditService.exportAccessLogs(params);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `access_logs_${format(new Date(), 'yyyy-MM-dd')}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
    } catch (error) {
      console.error('Error exporting logs:', error);
    }
  };

  const getActionBadge = (action, failed) => {
    // Brand outline; red only for failures and lockouts
    if (failed || action === 'lock') return 'bg-transparent text-red-600 border-red-200 hover:bg-transparent';
    if (action === 'login' || action === 'logout') return 'bg-transparent text-brand-primary border-brand-primary/30 hover:bg-transparent';
    return 'bg-transparent text-muted-foreground border-border hover:bg-transparent';
  };

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold text-foreground">Access Logs</h1>
          <p className="text-muted-foreground mt-1">Track user login and logout activities</p>
        </div>
      </div>

      {/* Statistics Cards */}
      {statistics && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4">
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Total Logins</CardDescription>
              <CardTitle className="text-2xl">{statistics.total_logins}</CardTitle>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Total Logouts</CardDescription>
              <CardTitle className="text-2xl">{statistics.total_logouts}</CardTitle>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Failed Attempts</CardDescription>
              <CardTitle className="text-2xl">{statistics.failed_attempts}</CardTitle>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Locked Accounts</CardDescription>
              <CardTitle className="text-2xl">{statistics.locked_accounts}</CardTitle>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Unique Users</CardDescription>
              <CardTitle className="text-2xl">{statistics.unique_users}</CardTitle>
            </CardHeader>
          </Card>
        </div>
      )}

      {/* Filters */}
      <Card>
        <CardContent className="p-4">
          {/* One row on wide screens: search grows, the rest keep their width. */}
          <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
            <div className="relative lg:flex-1 lg:min-w-[200px]">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
              <Input
                placeholder="Search by user or IP..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
                className="w-full pl-9"
              />
            </div>
            {/* Radix Select can't take an empty value — "all" stands for no filter. */}
            <Select value={actionFilter || 'all'} onValueChange={(v) => setActionFilter(v === 'all' ? '' : v)}>
              <SelectTrigger className="lg:w-44">
                <SelectValue placeholder="All Actions" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Actions</SelectItem>
                <SelectItem value="login">Login</SelectItem>
                <SelectItem value="logout">Logout</SelectItem>
                <SelectItem value="lock">Account Locked</SelectItem>
              </SelectContent>
            </Select>
            <Input
              type="date"
              aria-label="Start date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="lg:w-40"
            />
            <Input
              type="date"
              aria-label="End date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="lg:w-40"
            />
            <div className="flex gap-2 shrink-0">
              <Button onClick={handleSearch} className="flex-1 lg:flex-none">
                <Search className="h-4 w-4 mr-2" />
                Search
              </Button>
              <Button
                variant="outline"
                className="flex-1 lg:flex-none"
                onClick={() => {
                  setSearchTerm('');
                  setActionFilter('');
                  setStartDate('');
                  setEndDate('');
                  setCurrentPage(1);
                  fetchLogs();
                }}
              >
                <RefreshCw className="h-4 w-4 mr-2" />
                Reset
              </Button>
              <ExportButtons csv={handleExport} className="sm:ml-0" />
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Logs Table */}
      <Card>
        <CardHeader>
          <CardTitle>Access History</CardTitle>
          <CardDescription>Showing {logs.length} of {pagination.count} records</CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <InlineSpinner label="Loading access logs…" />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>User</TableHead>
                  <TableHead>Action</TableHead>
                  <TableHead>IP Address</TableHead>
                  <TableHead>Device</TableHead>
                  <TableHead>Time</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {logs.map((log) => (
                  <TableRow key={log.id}>
                    <TableCell>
                      <span className="font-medium whitespace-nowrap">{log.user_full_name}</span>
                    </TableCell>
                    <TableCell>
                      <Badge variant="outline" className={cn("font-medium whitespace-nowrap", getActionBadge(log.action, log.action_display?.endsWith("failed")))}>
                        {(log.action_display || '').replace(/_/g, ' ')}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      {log.ip_address || 'N/A'}
                    </TableCell>
                    <TableCell>
                      <span className="whitespace-nowrap">{log.device_info?.device_type || 'Unknown'} - {log.device_info?.browser || 'Unknown'}</span>
                    </TableCell>
                    <TableCell>
                      <span className="whitespace-nowrap">{format(new Date(log.created_at), 'MMM dd, yyyy HH:mm')}</span>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}

          {/* Pagination */}
          {pagination.count > 20 && (
            <div className="flex items-center justify-between mt-4">
              <Button
                variant="outline"
                onClick={() => setCurrentPage(currentPage - 1)}
                disabled={!pagination.previous}
              >
                Previous
              </Button>
              <span className="text-sm text-muted-foreground">
                Page {currentPage} of {Math.ceil(pagination.count / 20)}
              </span>
              <Button
                variant="outline"
                onClick={() => setCurrentPage(currentPage + 1)}
                disabled={!pagination.next}
              >
                Next
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
};

export default AccessLogs;