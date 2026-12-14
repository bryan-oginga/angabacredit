import { useNavigate } from 'react-router-dom';
import { useContext } from 'react';
import { useAuth } from '@/hooks/auth/useAuth';

export default function NotFoundPage() {
  const navigate = useNavigate();
  const auth = useAuth(); // useContext never throws, returns null if no provider

  const handleGoHome = () => {
    if (auth?.isMember) {
      navigate('/member/dashboard');
    } else if (auth?.isShareholder) {
      navigate('/shareholder/dashboard');
    } else if (auth?.isStaff) {
      navigate('/dashboard');
    } else {
      navigate('/login');
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-background">
      <div className="max-w-md w-full text-center">
        <div className="text-6xl font-bold text-red-600 mb-4">404</div>
        <h1 className="text-3xl font-bold text-foreground mb-2">Page Not Found</h1>
        <p className="text-muted-foreground mb-6">
         The Page Does Not Exist
        </p>
        <button
          onClick={handleGoHome}
          className="inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md text-white bg-blue-600 hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500"
        >
         Home
        </button>
      </div>
    </div>
  );
}