import { apiErrorMessage } from "@/utils/apiError";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "@/hooks/auth/useAuth";
import ProfileService from "@/services/api/ProfileService";
import AuthService from "@/services/api/AuthServices";
import { tokenStorage } from "@/services/storage/token";
import {
  Card, CardContent, CardDescription, CardHeader, CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import {
  Loader2, User, Mail, Phone, Building, Shield, Lock, Camera,
  Save, X, CheckCircle, AlertCircle, Eye, EyeOff, Calendar,
  MapPin, CreditCard, Key, Info, UserCircle, Clock, AlertTriangle, User as UserIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";

// ─────────────────────────────────────────────────────────────────────────────
// FIELD POLICY
//
// LOCKED_FIELDS  →  KYC / registration data. Cannot be changed self-service.
//                   Requires a staff member to update after identity verification.
//
// Password       →  Fully self-service. Backend returns new tokens after change
//                   so the session stays alive.
// ─────────────────────────────────────────────────────────────────────────────
const LOCKED_FIELDS = [
  { key: "first_name",   label: "First Name",    Icon: User  },
  { key: "last_name",    label: "Last Name",     Icon: User  },
  { key: "phone_number", label: "Phone Number",  Icon: Phone },
  { key: "email",        label: "Email Address", Icon: Mail  },
];

export default function MemberProfilePage() {
  const { user } = useAuth();
  const [loading, setLoading]       = useState(true);
  const [profileData, setProfileData] = useState(null);
  const [activeTab, setActiveTab]   = useState("profile");
  const [toast, setToast]           = useState(null);

  // Password state
  const [isEditingPassword, setIsEditingPassword] = useState(false);
  const [passwordForm, setPasswordForm] = useState({
    current_password: "", new_password: "", confirm_password: "",
  });
  const [showPasswords, setShowPasswords] = useState({
    current: false, new: false, confirm: false,
  });
  const [savingPassword, setSavingPassword] = useState(false);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  useEffect(() => { fetchProfile(); }, []);

  const fetchProfile = async () => {
    setLoading(true);
    try {
      const response = await ProfileService.fetchProfile();
      setProfileData(response);
    } catch (err) {
      showToast("error", apiErrorMessage(err, "Failed to load profile data"));
    } finally {
      setLoading(false);
    }
  };

  // ── Password change — the ONLY self-service mutation ─────────────────────
  const handlePasswordUpdate = async (e) => {
    e.preventDefault();

    if (passwordForm.new_password !== passwordForm.confirm_password) {
      showToast("error", "New passwords do not match"); return;
    }
    if (passwordForm.new_password.length < 8) {
      showToast("error", "Password must be at least 8 characters"); return;
    }
    if (passwordForm.new_password === passwordForm.current_password) {
      showToast("error", "New password must differ from your current one"); return;
    }

    setSavingPassword(true);
    try {
      const response = await AuthService.change_password({
        old_password: passwordForm.current_password,
        new_password: passwordForm.new_password,
      });

      // ✅ set_password() invalidates the old JWT. The backend returns fresh
      // tokens — store them immediately so the user stays logged in.
      if (response?.access && response?.refresh) {
        tokenStorage.setTokens(response.access, response.refresh);
      }

      setPasswordForm({ current_password: "", new_password: "", confirm_password: "" });
      setIsEditingPassword(false);
      showToast("success", "Password changed successfully!");
    } catch (err) {
      showToast("error", err.response?.data?.message || "Failed to change password");
    } finally {
      setSavingPassword(false);
    }
  };

  const cancelPasswordEdit = () => {
    setIsEditingPassword(false);
    setPasswordForm({ current_password: "", new_password: "", confirm_password: "" });
  };

  // ── Loading / error states ────────────────────────────────────────────────
  if (loading) {
    return (
      <div className="flex flex-col justify-center items-center min-h-screen bg-background">
        <Loader2 className="animate-spin h-8 w-8 text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading profile…</span>
      </div>
    );
  }

  if (!profileData) {
    return (
      <div className="min-h-screen bg-background p-6">
        <Alert variant="destructive" className="max-w-2xl mx-auto">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>Failed to load profile data. Please refresh.</AlertDescription>
        </Alert>
      </div>
    );
  }

  const fullName =
    `${profileData.first_name || ""} ${profileData.last_name || ""}`.trim() || "Client";

  const TABS = [
    { id: "profile",  label: "Profile",  icon: UserCircle },
    { id: "security", label: "Security", icon: Shield     },
    { id: "activity", label: "Activity", icon: Clock      },
  ];

  return (
    <div className="min-h-screen bg-background p-6">

      {/* ── Toast ──────────────────────────────────────────────────────────── */}
      {toast && (
        <div className="fixed top-4 right-4 z-[100] animate-in slide-in-from-top">
          <Alert className={cn(
            "flex items-center gap-3 shadow-lg max-w-md border",
            toast.type === "success" ? "bg-green-50 border-green-200" : "bg-red-50 border-red-200"
          )}>
            {toast.type === "success"
              ? <CheckCircle className="h-5 w-5 text-green-600 shrink-0" />
              : <AlertCircle  className="h-5 w-5 text-red-600 shrink-0"   />}
            <AlertDescription className={toast.type === "success" ? "text-green-800" : "text-red-800"}>
              {toast.message}
            </AlertDescription>
            <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="ml-auto h-6 w-6 p-0">
              <X className="h-4 w-4" />
            </Button>
          </Alert>
        </div>
      )}

      <div className="max-w-6xl mx-auto space-y-6">

        {/* ── Page title ─────────────────────────────────────────────────── */}
        <div className="space-y-1">
          <h1 className="text-3xl font-bold text-brand-primary flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-brand-primary">
              <User className="h-5 w-5 text-white" />
            </div>
            My Profile
          </h1>
          <p className="text-sm text-muted-foreground pl-1">
            View your account information and manage your password
          </p>
        </div>

        {/* ── Profile hero card ──────────────────────────────────────────── */}
        <Card className="border border-border shadow-md">
          <CardContent className="pt-6">
            <div className="flex flex-col md:flex-row items-start md:items-center gap-6">
              <div className="relative">
                <Avatar className="h-24 w-24 border-4 border-brand-primary/20">
                  <AvatarImage src={profileData.profile_picture} alt={fullName} />
                  <AvatarFallback className="text-2xl bg-brand-primary text-white"><UserIcon className="h-10 w-10" /></AvatarFallback>
                </Avatar>
                <Button
                  size="sm"
                  className="absolute bottom-0 right-0 h-8 w-8 rounded-full bg-brand-primary hover:bg-brand-primary/90 text-white p-0"
                >
                  <Camera className="h-4 w-4" />
                </Button>
              </div>

              <div className="flex-1 space-y-2">
                <div>
                  <h2 className="text-2xl font-bold text-foreground">{fullName}</h2>
                  <p className="text-sm text-muted-foreground">{profileData.email}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Badge className="bg-brand-primary text-white">
                    <Shield className="h-3 w-3 mr-1" />
                    {profileData.role_display || "Client"}
                  </Badge>
                  {profileData.is_active && (
                    <Badge className="bg-green-50 border-green-200 text-green-700 border">
                      <CheckCircle className="h-3 w-3 mr-1" />Active
                    </Badge>
                  )}
                  {profileData.membership_number && (
                    <Badge variant="outline" className="border-border">
                      <CreditCard className="h-3 w-3 mr-1" />
                      {profileData.membership_number}
                    </Badge>
                  )}
                </div>
              </div>

              <div className="text-right shrink-0">
                <p className="text-xs text-muted-foreground uppercase tracking-wide mb-1">Client since</p>
                <div className="flex items-center gap-2 text-sm text-muted-foreground">
                  <Calendar className="h-4 w-4 text-muted-foreground" />
                  {profileData.date_joined
                    ? new Date(profileData.date_joined).toLocaleDateString("en-US", {
                        month: "short", day: "numeric", year: "numeric",
                      })
                    : "—"}
                </div>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* ── Tabs ───────────────────────────────────────────────────────── */}
        <div className="flex gap-1 border-b border-border">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setActiveTab(id)}
              className={cn(
                "flex items-center gap-2 px-4 py-3 text-sm font-medium transition-colors border-b-2 -mb-px",
                activeTab === id
                  ? "border-brand-primary text-brand-primary"
                  : "border-transparent text-muted-foreground hover:text-foreground hover:border-border"
              )}
            >
              <Icon className="h-4 w-4" />
              {label}
            </button>
          ))}
        </div>

        {/* ══════════════════════════════════════════════════════════════════
            PROFILE TAB
        ══════════════════════════════════════════════════════════════════ */}
        {activeTab === "profile" && (
          <div className="grid gap-6 lg:grid-cols-2">

            {/* Registration Details — locked */}
            <Card className="border border-border shadow-md">
              <CardHeader className="pb-4 bg-muted border-b">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <UserCircle className="h-5 w-5 text-brand-primary" />
                      Registration Details
                    </CardTitle>
                    <CardDescription className="text-xs mt-1">
                      Your KYC-verified information
                    </CardDescription>
                  </div>
                  {/* ── NO edit button — intentional ── */}
                  <Badge variant="outline" className="border-amber-300 bg-amber-50 text-amber-700 text-xs gap-1">
                    <Lock className="h-3 w-3" />
                    Protected
                  </Badge>
                </div>
              </CardHeader>

              <CardContent className="pt-4 space-y-4">
                {/* Policy notice */}
                <Alert className="bg-amber-50 border-amber-200">
                  <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0" />
                  <AlertDescription className="text-amber-800 text-xs leading-relaxed">
                    <strong>These details cannot be changed self-service.</strong> To update your
                    name, phone number, or email, visit a branch or contact your loan officer.
                    Identity verification is required.
                  </AlertDescription>
                </Alert>

                {/* Locked fields — display only */}
                {LOCKED_FIELDS.map(({ key, label, Icon }) => (
                  <div key={key}>
                    <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">{label}</p>
                    <div className="flex items-center gap-2">
                      <Icon className="h-4 w-4 text-muted-foreground shrink-0" />
                      <p className="text-sm text-foreground flex-1">{profileData[key] || "—"}</p>
                      <Lock className="h-3 w-3 text-muted-foreground/40 shrink-0" />
                    </div>
                  </div>
                ))}

                {/* Address — not KYC-critical, shown but also read-only here */}
                <div>
                  <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">Address</p>
                  <div className="flex items-start gap-2">
                    <MapPin className="h-4 w-4 text-muted-foreground mt-0.5 shrink-0" />
                    <p className="text-sm text-foreground">{profileData.address || "—"}</p>
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* Account Details — system-managed, read-only */}
            <Card className="border border-border shadow-md">
              <CardHeader className="pb-4 bg-muted border-b">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Info className="h-5 w-5 text-brand-primary" />
                  Account Details
                </CardTitle>
                <CardDescription className="text-xs mt-1">
                  System-managed information
                </CardDescription>
              </CardHeader>

              <CardContent className="pt-4 space-y-4">
                <div>
                  <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">Role</p>
                  <div className="flex items-center gap-2">
                    <Shield className="h-4 w-4 text-muted-foreground" />
                    <Badge className="bg-brand-primary/10 text-brand-primary border-brand-primary/20 border">
                      {profileData.role_display || "Client"}
                    </Badge>
                  </div>
                </div>

                {profileData.membership_number && (
                  <div>
                    <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">Membership No.</p>
                    <div className="flex items-center gap-2">
                      <CreditCard className="h-4 w-4 text-muted-foreground" />
                      <p className="text-sm font-mono text-foreground">{profileData.membership_number}</p>
                    </div>
                  </div>
                )}

                <div>
                  <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">Status</p>
                  <Badge className={cn(
                    "border",
                    profileData.is_active
                      ? "bg-green-50 border-green-200 text-green-700"
                      : "bg-red-50 border-red-200 text-red-700"
                  )}>
                    {profileData.is_active
                      ? <><CheckCircle className="h-3 w-3 mr-1" />Active</>
                      : <><AlertCircle  className="h-3 w-3 mr-1" />Inactive</>}
                  </Badge>
                </div>

                <div>
                  <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">Date Joined</p>
                  <div className="flex items-center gap-2">
                    <Calendar className="h-4 w-4 text-muted-foreground" />
                    <p className="text-sm text-foreground">
                      {profileData.date_joined
                        ? new Date(profileData.date_joined).toLocaleDateString("en-US", {
                            month: "long", day: "numeric", year: "numeric",
                          })
                        : "—"}
                    </p>
                  </div>
                </div>

                {profileData.last_login && (
                  <div>
                    <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">Last Login</p>
                    <div className="flex items-center gap-2">
                      <Clock className="h-4 w-4 text-muted-foreground" />
                      <p className="text-sm text-foreground">
                        {new Date(profileData.last_login).toLocaleString("en-US", {
                          month: "short", day: "numeric", year: "numeric",
                          hour: "2-digit", minute: "2-digit",
                        })}
                      </p>
                    </div>
                  </div>
                )}

                {/* Verification status */}
                <div>
                  <p className="text-xs font-semibold text-muted-foreground mb-2 uppercase">Verification</p>
                  <div className="space-y-2">
                    {[
                      { label: "Email",       verified: profileData.is_email_verified, Icon: Mail  },
                      { label: "Phone",       verified: profileData.is_phone_verified, Icon: Phone },
                    ].map(({ label, verified, Icon }) => (
                      <div key={label} className="flex items-center gap-2">
                        <Icon className="h-4 w-4 text-muted-foreground" />
                        <span className="text-xs text-muted-foreground flex-1">{label}</span>
                        <Badge className={cn(
                          "text-xs border",
                          verified
                            ? "bg-green-50 border-green-200 text-green-700"
                            : "bg-muted border-border text-muted-foreground"
                        )}>
                          {verified ? "Verified" : "Unverified"}
                        </Badge>
                      </div>
                    ))}
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        )}

        {/* ══════════════════════════════════════════════════════════════════
            SECURITY TAB
            Password is self-service. Everything else requires staff.
        ══════════════════════════════════════════════════════════════════ */}
        {activeTab === "security" && (
          <div className="grid gap-6 lg:grid-cols-2 max-w-4xl">

            {/* Password change */}
            <Card className="border border-border shadow-md">
              <CardHeader className="pb-4 bg-muted border-b">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <Lock className="h-5 w-5 text-brand-primary" />
                      Password
                    </CardTitle>
                    <CardDescription className="text-xs mt-1">
                      Change your password at any time — no staff needed
                    </CardDescription>
                  </div>
                  {!isEditingPassword && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setIsEditingPassword(true)}
                      className="hover:bg-brand-primary/10 hover:text-brand-primary"
                    >
                      Change
                    </Button>
                  )}
                </div>
              </CardHeader>

              <CardContent className="pt-4">
                {isEditingPassword ? (
                  <form onSubmit={handlePasswordUpdate} className="space-y-4">
                    <Alert className="bg-blue-50 border-blue-200">
                      <Info className="h-4 w-4 text-blue-600" />
                      <AlertDescription className="text-blue-800 text-xs">
                        Minimum 8 characters. Use a mix of letters, numbers, and symbols.
                      </AlertDescription>
                    </Alert>

                    {[
                      { id: "current_password", label: "Current Password",     key: "current", Icon: Lock },
                      { id: "new_password",      label: "New Password",         key: "new",     Icon: Key  },
                      { id: "confirm_password",  label: "Confirm New Password", key: "confirm", Icon: Key  },
                    ].map(({ id, label, key, Icon }) => (
                      <div key={id} className="space-y-2">
                        <Label htmlFor={id}>{label}</Label>
                        <div className="relative">
                          <Icon className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                          <Input
                            id={id}
                            type={showPasswords[key] ? "text" : "password"}
                            value={passwordForm[id]}
                            onChange={(e) =>
                              setPasswordForm({ ...passwordForm, [id]: e.target.value })
                            }
                            className="pl-10 pr-10"
                            required
                          />
                          <button
                            type="button"
                            onClick={() =>
                              setShowPasswords({ ...showPasswords, [key]: !showPasswords[key] })
                            }
                            className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-muted-foreground"
                          >
                            {showPasswords[key]
                              ? <EyeOff className="h-4 w-4" />
                              : <Eye    className="h-4 w-4" />}
                          </button>
                        </div>
                      </div>
                    ))}

                    <div className="flex gap-2 pt-2">
                      <Button
                        type="submit"
                        disabled={savingPassword}
                        className="bg-brand-primary hover:bg-brand-primary/90 flex-1"
                      >
                        {savingPassword
                          ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Updating…</>
                          : <><Save    className="mr-2 h-4 w-4"              />Update Password</>}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        onClick={cancelPasswordEdit}
                        disabled={savingPassword}
                      >
                        Cancel
                      </Button>
                    </div>
                  </form>
                ) : (
                  <div className="py-6 text-center">
                    <Lock className="h-10 w-10 text-muted-foreground/40 mx-auto mb-3" />
                    <p className="text-sm text-muted-foreground">Click "Change" to update your password</p>
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Staff intervention panel */}
            <Card className="border border-amber-200 bg-amber-50/40 shadow-md">
              <CardHeader className="pb-4 border-b border-amber-200">
                <CardTitle className="flex items-center gap-2 text-base text-amber-800">
                  <AlertTriangle className="h-5 w-5 text-amber-600" />
                  Need to Change Registration Details?
                </CardTitle>
                <CardDescription className="text-xs mt-1 text-amber-700">
                  Some changes require staff verification for your protection
                </CardDescription>
              </CardHeader>

              <CardContent className="pt-4 space-y-4">
                <p className="text-sm text-amber-800 leading-relaxed">
                  The following details are part of your KYC record and can only be
                  updated by a staff member after verifying your identity:
                </p>

                <div className="space-y-2">
                  {LOCKED_FIELDS.map(({ label, Icon }) => (
                    <div key={label} className="flex items-center gap-2 text-sm text-amber-800">
                      <Lock className="h-3.5 w-3.5 text-amber-500 shrink-0" />
                      {label}
                    </div>
                  ))}
                </div>

                <div className="pt-3 border-t border-amber-200 space-y-2">
                  <p className="text-xs font-semibold text-amber-800 uppercase tracking-wide">
                    How to request a change
                  </p>
                  <ul className="space-y-1.5 text-xs text-amber-700">
                    <li>• Visit your nearest branch with a valid government ID</li>
                    <li>• Contact your assigned loan officer directly</li>
                    <li>• Call or email us — the details are on the <Link to="/member/support" className="font-semibold underline underline-offset-2">Support</Link> page</li>
                  </ul>
                </div>
              </CardContent>
            </Card>
          </div>
        )}

        {/* ══════════════════════════════════════════════════════════════════
            ACTIVITY TAB
        ══════════════════════════════════════════════════════════════════ */}
        {activeTab === "activity" && (
          <Card className="border border-border shadow-md">
            <CardHeader className="pb-4 bg-muted border-b">
              <CardTitle className="flex items-center gap-2 text-base">
                <Clock className="h-5 w-5 text-brand-primary" />
                Recent Activity
              </CardTitle>
              <CardDescription className="text-xs mt-1">
                Login history and account activity
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="text-center py-12">
                <Clock className="h-12 w-12 text-muted-foreground/40 mx-auto mb-3" />
                <p className="text-sm font-medium text-muted-foreground">No recent activity</p>
                <p className="text-xs text-muted-foreground mt-1">
                  Activity logs will appear here once available
                </p>
              </div>
            </CardContent>
          </Card>
        )}

      </div>
    </div>
  );
}