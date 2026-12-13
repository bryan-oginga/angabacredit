import  useAuth  from "@/hooks/auth/useAuth";

export function useCurrentUser() {
    const { user, loading } = useAuth();
    return {
        user_inititals: user ? `${user.first_name[0]}${user.last_name[0]}` : '',
        user_full_name: user ? `${user.first_name} ${user.last_name}` : '',
        user_email: user ? user.email : '',
        loading
    };

}