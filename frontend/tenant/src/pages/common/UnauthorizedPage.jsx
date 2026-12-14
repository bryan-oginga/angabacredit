import { useNavigate } from 'react-router-dom';
import { useAuth } from '@/hooks/auth/useAuth';

export default function UnauthorizedPage() {
  const navigate = useNavigate();
  const { isMember, isStaff, isShareholder } = useAuth();

  const handleGoHome = () => {
    if (isMember) {
      navigate('/member/dashboard');
    } else if (isShareholder) {
      navigate('/shareholder/dashboard');
    } else if (isStaff) {
      navigate('/dashboard');
    } else {
      navigate('/login');
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-background">
      <div className="max-w-md w-full text-center">
        <div className="text-6xl font-bold text-red-600 mb-4">403</div>
        <h1 className="text-3xl font-bold text-foreground mb-2">
          Access Denied
        </h1>

        <p className="text-muted-foreground mb-6">
          You don't have permission to access this page.
        </p>

        <button
          onClick={handleGoHome}
          className="inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md text-white bg-blue-600 hover:bg-blue-700"
        >
          Go to Dashboard
        </button>
      </div>
    </div>
  );
}