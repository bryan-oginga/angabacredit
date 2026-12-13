import { Component } from 'react';
import { AlertTriangle, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';

/**
 * Catches render-time exceptions inside a routed page. Without this, an
 * uncaught error anywhere in a page's render (e.g. a malformed API
 * response shape) unmounts the entire React tree, which shows up to the
 * user as the page flashing its content then going blank white — no error,
 * no way back except a manual browser refresh.
 */
export class RouteErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error('[RouteErrorBoundary] caught render error:', error, info);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="flex min-h-[60vh] items-center justify-center p-6">
          <div className="max-w-md text-center space-y-4">
            <AlertTriangle className="mx-auto h-6 w-6 text-red-600" />
            <div>
              <p className="text-base font-semibold text-foreground">This page hit an unexpected error</p>
              <p className="text-sm text-muted-foreground mt-1">
                Try reloading the page. If it keeps happening, let support know what you were doing.
              </p>
            </div>
            <Button onClick={() => window.location.reload()} className="gap-2">
              <RefreshCw className="h-4 w-4" />
              Reload page
            </Button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export default RouteErrorBoundary;
