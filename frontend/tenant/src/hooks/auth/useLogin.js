import { useState } from "react";
import { useAuth } from "@/hooks/auth/useAuth";
import { authErrorMessage } from "@/components/auth/authUi";

export function useLogin() {
  const { login, verifyOtp } = useAuth();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [otpRequired, setOtpRequired] = useState(false);
  const [loginRef, setLoginRef] = useState(null);
  const [otpMessage, setOtpMessage] = useState(null);

  const handleLogin = async (email, password, hp = '') => {
    setLoading(true);
    try {
      const result = await login(email, password, hp);
      if (result.otpRequired) {
        setOtpRequired(true);
        setLoginRef(result.loginRef);
        setOtpMessage(result.message);
        setError(null);
      } else if (!result.success) {
        setError(result.error || "Authentication failed. Please check your credentials.");
      } else {
        setError(null);
      }
    } catch (err) {
      setError(authErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (code) => {
    setLoading(true);
    try {
      const result = await verifyOtp(loginRef, code);
      if (!result.success) {
        setError(result.error || "Invalid or expired code.");
      } else {
        setError(null);
      }
    } catch (err) {
      setError(authErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const cancelOtp = () => {
    setOtpRequired(false);
    setLoginRef(null);
    setOtpMessage(null);
    setError(null);
  };

  const clearError = () => setError(null);

  return {
    handleLogin, loading, error, clearError,
    otpRequired, otpMessage, handleVerifyOtp, cancelOtp,
  };
}
