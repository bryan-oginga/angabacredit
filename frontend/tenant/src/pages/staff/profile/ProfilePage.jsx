import { apiErrorMessage } from "@/utils/apiError";
import { useEffect, useState } from "react";
import { useAuth } from "@/hooks/auth/useAuth";
import ProfileService from "@/services/api/ProfileService";
import AuthService from "@/services/api/AuthServices";
import {
  Card, CardContent, CardDescription, CardHeader, CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Switch } from "@/components/ui/switch";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import {
  Loader2, User, Mail, Phone, Building, Shield, Lock,
  Camera, Save, X, CheckCircle, AlertCircle, Edit,
  Eye, EyeOff, Calendar, MapPin, CreditCard, Key,
  Info, UserCircle, Clock, ShieldCheck, User as UserIcon, BadgeCheck, BadgeX,
} from "lucide-react";
import { cn } from "@/lib/utils";

const formatDate = (value) =>
  value
    ? new Date(value).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric" })
    : "—";

const formatDateTime = (value) =>
  new Date(value).toLocaleString("en-KE", {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  });

const timeAgo = (value) => {
  const minutes = Math.round((Date.now() - new Date(value).getTime()) / 60000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? "" : "s"} ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days} day${days === 1 ? "" : "s"} ago`;
  return formatDate(value);
};

const NameTile = ({ label, value }) => (
  <div className="rounded-xl bg-muted/50 px-4 py-3">
    <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">{label}</p>
    <p className="mt-1 text-[15px] font-semibold text-foreground truncate">{value || "—"}</p>
  </div>
);

const InfoRow = ({ icon: Icon, label, value, href, emptyHint, onAdd }) => (
  <div className="flex items-center gap-4 px-4 py-3.5">
    <Icon className="h-4 w-4 shrink-0 text-brand-primary" />
    <div className="min-w-0 flex-1">
      <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">{label}</p>
      {value ? (
        href ? (
          <a href={href} className="mt-0.5 block truncate text-sm font-medium text-foreground hover:text-brand-primary">
            {value}
          </a>
        ) : (
          <p className="mt-0.5 text-sm font-medium text-foreground break-words">{value}</p>
        )
      ) : (
        <p className="mt-0.5 text-sm text-muted-foreground italic">{emptyHint || "—"}</p>
      )}
    </div>
    {!value && onAdd && (
      <button type="button" onClick={onAdd}
        className="shrink-0 rounded-full border border-brand-primary/30 px-3 py-1 text-xs font-semibold text-brand-primary hover:bg-brand-primary/10">
        Add
      </button>
    )}
  </div>
);

// Icon colour only — no tinted square behind it.
const TILE_TONES = {
  brand: "text-brand-primary",
  good:  "text-green-700 dark:text-green-400",
  bad:   "text-red-700 dark:text-red-400",
};

const DetailTile = ({ icon: Icon, label, children, hint, wide, tone = "brand" }) => (
  <div className={cn("rounded-xl border border-border bg-muted/30 p-3.5", wide && "col-span-2")} title={hint}>
    <div className="flex items-center gap-2">
      <Icon className={cn("h-3.5 w-3.5 shrink-0", TILE_TONES[tone])} />
      <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">{label}</p>
    </div>
    <div className="mt-2 text-sm font-semibold text-foreground truncate">{children}</div>
  </div>
);

const ProfilePage = () => {
  const { user } = useAuth();

  const [loading, setLoading]         = useState(true);
  const [profileData, setProfileData] = useState(null);
  const [activeTab, setActiveTab]     = useState("profile");
  const [toast, setToast]             = useState(null);

  const [isEditingProfile, setIsEditingProfile]   = useState(false);
  const [isEditingPassword, setIsEditingPassword] = useState(false);
  const [profileForm, setProfileForm]   = useState({});
  const [passwordForm, setPasswordForm] = useState({
    current_password: "", new_password: "", confirm_password: "",
  });
  const [showPasswords, setShowPasswords] = useState({
    current: false, new: false, confirm: false,
  });
  const [savingProfile, setSavingProfile]     = useState(false);
  const [savingPassword, setSavingPassword]   = useState(false);
  const [uploadingPicture, setUploadingPicture] = useState(false);
  const [savingOtp, setSavingOtp]             = useState(false);
  const [confirmDisableOtp, setConfirmDisableOtp] = useState(false);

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
      setProfileForm({
        first_name:   response.first_name   || "",
        last_name:    response.last_name    || "",
        email:        response.email        || "",
        phone_number: response.phone_number || "",
        address:      response.address      || "",
      });
    } catch (err) {
      console.error("Failed to fetch profile:", err);
      showToast("error", apiErrorMessage(err, "Failed to load profile data"));
    } finally {
      setLoading(false);
    }
  };

  const handleProfileUpdate = async (e) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      const updated = await ProfileService.updateProfile(profileForm);
      setProfileData({ ...profileData, ...updated });
      setIsEditingProfile(false);
      showToast("success", "Profile updated successfully!");
    } catch (err) {
      console.error("Failed to update profile:", err);
      showToast("error", err.response?.data?.message || "Failed to update profile");
    } finally {
      setSavingProfile(false);
    }
  };

  const handlePasswordUpdate = async (e) => {
    e.preventDefault();
    if (passwordForm.new_password !== passwordForm.confirm_password) {
      showToast("error", "New passwords do not match"); return;
    }
    if (passwordForm.new_password.length < 8) {
      showToast("error", "Password must be at least 8 characters long"); return;
    }
    setSavingPassword(true);
    try {
      await AuthService.change_password({
        old_password: passwordForm.current_password,
        new_password: passwordForm.new_password,
      });
      setPasswordForm({ current_password: "", new_password: "", confirm_password: "" });
      setIsEditingPassword(false);
      showToast("success", "Password changed successfully!");
    } catch (err) {
      console.error("Failed to change password:", err);
      showToast("error", err.response?.data?.message || "Failed to change password");
    } finally {
      setSavingPassword(false);
    }
  };

  // ── Two-factor authentication (self-service) ────────────────────────────
  const applyOtpChange = async (nextEnabled) => {
    setSavingOtp(true);
    try {
      const updated = await ProfileService.updateProfile({ otp_login_enabled: nextEnabled });
      setProfileData((prev) => ({ ...prev, otp_login_enabled: updated.otp_login_enabled }));
      showToast(
        "success",
        nextEnabled
          ? "Two-factor authentication enabled."
          : "Two-factor authentication disabled."
      );
    } catch (err) {
      console.error("Failed to update two-factor authentication:", err);
      showToast("error", err.response?.data?.message || "Failed to update two-factor authentication");
    } finally {
      setSavingOtp(false);
    }
  };

  const handleOtpToggle = (nextEnabled) => {
    if (nextEnabled) {
      applyOtpChange(true);
    } else {
      setConfirmDisableOtp(true);
    }
  };

  // ── Profile picture ──────────────────────────────────────────────────────
  // Creates a detached <input type="file"> on document.body so NO CSS from
  // the component tree (overflow:hidden, pointer-events, z-index) can block it.
  const handlePictureClick = () => {
    const input = document.createElement("input");
    input.type   = "file";
    input.accept = "image/jpeg,image/png,image/webp,image/gif";
    input.style.cssText = "position:fixed;top:-9999px;left:-9999px;opacity:0";
    document.body.appendChild(input);

    input.addEventListener("change", async () => {
      const file = input.files?.[0];
      document.body.removeChild(input);
      if (!file) return;

      if (!file.type.startsWith("image/")) {
        showToast("error", "Please select a valid image file"); return;
      }
      if (file.size > 5 * 1024 * 1024) {
        showToast("error", "Image must be smaller than 5MB"); return;
      }

      setUploadingPicture(true);
      try {
        const updated = await ProfileService.updateProfilePicture(file);
        setProfileData((prev) => ({ ...prev, profile_picture: updated.profile_picture }));
        showToast("success", "Profile picture updated!");
      } catch (err) {
        showToast("error", err.response?.data?.message || "Failed to upload picture");
      } finally {
        setUploadingPicture(false);
      }
    });

    input.click();
  };

  const handleCancelEdit = () => {
    setIsEditingProfile(false);
    setProfileForm({
      first_name:   profileData.first_name   || "",
      last_name:    profileData.last_name    || "",
      email:        profileData.email        || "",
      phone_number: profileData.phone_number || "",
      address:      profileData.address      || "",
    });
  };

  const handleCancelPasswordEdit = () => {
    setIsEditingPassword(false);
    setPasswordForm({ current_password: "", new_password: "", confirm_password: "" });
    setShowPasswords({ current: false, new: false, confirm: false });
  };

  if (loading) {
    return (
      <div className="flex flex-col justify-center items-center min-h-screen bg-background">
        <Loader2 className="animate-spin h-8 w-8 text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading profile...</span>
      </div>
    );
  }

  if (!profileData) {
    return (
      <div className="min-h-screen bg-background p-6">
        <Alert variant="destructive" className="max-w-2xl mx-auto">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>Failed to load profile data</AlertDescription>
        </Alert>
      </div>
    );
  }

  const fullName = `${profileData.first_name || ""} ${profileData.last_name || ""}`.trim() || "User";

  const tabs = [
    { id: "profile",  label: "Profile Information", icon: UserCircle },
    { id: "security", label: "Security",            icon: Shield     },
    { id: "activity", label: "Activity",            icon: Clock      },
  ];

  return (
    <div className="min-h-screen bg-background p-6">

      {toast && (
        <div className="fixed top-4 right-4 z-[100] animate-in slide-in-from-top">
          <Alert className={cn(
            "flex items-center gap-3 shadow-lg max-w-md border",
            toast.type === "success" ? "bg-green-50 border-green-200" : "bg-red-50 border-red-200"
          )}>
            {toast.type === "success"
              ? <CheckCircle className="h-5 w-5 text-green-600 shrink-0" />
              : <AlertCircle  className="h-5 w-5 text-red-600   shrink-0" />}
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

        <div className="space-y-2">
          <h1 className="text-3xl font-bold text-brand-primary flex items-center gap-3">
            Profile
          </h1>
          <p className="text-sm text-muted-foreground">Manage your personal information and account settings</p>
        </div>

        {/* Profile header card */}
        <Card className="border border-border shadow-md">
          <CardContent className="pt-6">
            <div className="flex flex-col md:flex-row items-start md:items-center gap-6">

              {/* Avatar + camera button */}
              <div className="relative">
                <Avatar className="h-24 w-24 border-4 border-brand-primary/20">
                  <AvatarImage src={profileData.profile_picture} alt={fullName} />
                  <AvatarFallback className="text-2xl bg-brand-primary text-white"><UserIcon className="h-10 w-10" /></AvatarFallback>
                </Avatar>
                <button
                  type="button"
                  onClick={handlePictureClick}
                  disabled={uploadingPicture}
                  title="Change profile picture"
                  className={cn(
                    "absolute bottom-0 right-0 h-8 w-8 rounded-full",
                    "bg-brand-primary hover:bg-brand-primary/90 text-white",
                    "flex items-center justify-center transition-colors",
                    "disabled:opacity-60 disabled:cursor-not-allowed"
                  )}
                >
                  {uploadingPicture
                    ? <Loader2 className="h-4 w-4 animate-spin" />
                    : <Camera  className="h-4 w-4" />}
                </button>
              </div>

              <div className="flex-1 space-y-2">
                <div>
                  {/* Same as the client page: a verified tick for an active account. */}
                  <h2 className="flex items-center gap-1.5 text-2xl font-bold text-foreground">
                    {fullName}
                    {profileData.is_active
                      ? <BadgeCheck className="h-6 w-6 shrink-0 fill-brand-primary text-white" aria-label="Active" />
                      : <BadgeX className="h-6 w-6 shrink-0 fill-red-600 text-white" aria-label="Inactive" />}
                  </h2>
                  <p className="text-sm text-muted-foreground">{profileData.email}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-brand-primary">
                    {profileData.role_display || "Client"}
                  </span>
                  {profileData.membership_number && (
                    <Badge variant="outline" className="border-border">
                      <CreditCard className="h-3 w-3 mr-1" />{profileData.membership_number}
                    </Badge>
                  )}
                </div>
                {profileData.organization && (
                  <div className="flex items-center gap-2 text-sm text-muted-foreground">
                    <Building className="h-4 w-4 text-muted-foreground" />{profileData.organization}
                  </div>
                )}
              </div>

              <div className="text-right">
                <p className="text-xs text-muted-foreground uppercase tracking-wide mb-1">Date Joined</p>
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

        {/* Tabs */}
        <div className="flex gap-2 border-b border-border">
          {tabs.map(({ id, label, icon: Icon }) => (
            <button key={id} onClick={() => setActiveTab(id)}
              className={cn(
                "flex items-center gap-2 px-4 py-3 text-sm font-medium transition-colors border-b-2 -mb-px",
                activeTab === id
                  ? "border-brand-primary text-brand-primary"
                  : "border-transparent text-muted-foreground hover:text-foreground hover:border-border"
              )}>
              <Icon className="h-4 w-4" />{label}
            </button>
          ))}
        </div>

        {/* Profile tab */}
        {activeTab === "profile" && (
          <div className="grid gap-6 lg:grid-cols-5">
            <Card className="lg:col-span-3 border border-border shadow-sm overflow-hidden">
              <div className="flex items-start justify-between gap-4 px-6 pt-6 pb-4">
                <div className="flex items-center gap-3">
                  <UserCircle className="h-5 w-5 shrink-0 text-brand-primary" />
                  <div>
                    <h3 className="text-base font-semibold text-foreground leading-tight">Personal Information</h3>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      {isEditingProfile ? "Make your changes and save" : "How colleagues and members reach you"}
                    </p>
                  </div>
                </div>
                {!isEditingProfile && (
                  <Button size="sm" variant="outline" onClick={() => setIsEditingProfile(true)}
                    className="h-8 rounded-full px-3 hover:bg-brand-primary/10 hover:text-brand-primary hover:border-brand-primary/40">
                    <Edit className="h-3.5 w-3.5 mr-1.5" />Edit
                  </Button>
                )}
              </div>
              <CardContent className="px-6 pb-6 pt-0">
                {isEditingProfile ? (
                  <form onSubmit={handleProfileUpdate} className="space-y-4">
                    <div className="grid grid-cols-2 gap-4">
                      <div className="space-y-2">
                        <Label htmlFor="first_name">First Name</Label>
                        <Input id="first_name" value={profileForm.first_name}
                          onChange={(e) => setProfileForm({ ...profileForm, first_name: e.target.value })} required />
                      </div>
                      <div className="space-y-2">
                        <Label htmlFor="last_name">Last Name</Label>
                        <Input id="last_name" value={profileForm.last_name}
                          onChange={(e) => setProfileForm({ ...profileForm, last_name: e.target.value })} required />
                      </div>
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="email">Email Address</Label>
                      <div className="relative">
                        <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                        <Input id="email" type="email" value={profileForm.email}
                          onChange={(e) => setProfileForm({ ...profileForm, email: e.target.value })}
                          className="pl-10" required />
                      </div>
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="phone_number">Phone Number</Label>
                      <div className="relative">
                        <Phone className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                        <Input id="phone_number" type="tel" value={profileForm.phone_number}
                          onChange={(e) => setProfileForm({ ...profileForm, phone_number: e.target.value })}
                          className="pl-10" />
                      </div>
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="address">Address</Label>
                      <div className="relative">
                        <MapPin className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
                        <textarea id="address" value={profileForm.address}
                          onChange={(e) => setProfileForm({ ...profileForm, address: e.target.value })}
                          className="w-full pl-10 min-h-[80px] px-3 py-2 text-sm border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-primary/20 focus:border-brand-primary"
                          placeholder="Enter your address" />
                      </div>
                    </div>
                    <div className="flex gap-2 pt-2">
                      <Button type="submit" disabled={savingProfile} className="bg-brand-primary hover:bg-brand-primary/90 flex-1">
                        {savingProfile
                          ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Saving...</>
                          : <><Save    className="mr-2 h-4 w-4" />Save Changes</>}
                      </Button>
                      <Button type="button" variant="outline" onClick={handleCancelEdit} disabled={savingProfile}>
                        Cancel
                      </Button>
                    </div>
                  </form>
                ) : (
                  <div className="space-y-4">
                    <div className="grid grid-cols-2 gap-3">
                      <NameTile label="First name" value={profileData.first_name} />
                      <NameTile label="Last name" value={profileData.last_name} />
                    </div>
                    <div className="divide-y divide-border rounded-xl border border-border">
                      <InfoRow icon={Mail} label="Email address" value={profileData.email}
                        href={profileData.email ? `mailto:${profileData.email}` : undefined} />
                      <InfoRow icon={Phone} label="Phone number" value={profileData.phone_number}
                        href={profileData.phone_number ? `tel:${profileData.phone_number}` : undefined} />
                      <InfoRow icon={MapPin} label="Address" value={profileData.address}
                        emptyHint="Not added yet" onAdd={() => setIsEditingProfile(true)} />
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>

            <Card className="lg:col-span-2 border border-border shadow-sm overflow-hidden">
              <div className="flex items-center gap-3 px-6 pt-6 pb-4">
                <Info className="h-5 w-5 shrink-0 text-brand-primary" />
                <div>
                  <h3 className="text-base font-semibold text-foreground leading-tight">Account Details</h3>
                  <p className="text-xs text-muted-foreground mt-0.5">Managed by your organization</p>
                </div>
              </div>
              <CardContent className="px-6 pb-6 pt-0">
                <div className="grid grid-cols-2 gap-3">
                  <DetailTile icon={Shield} label="Role">
                    <span className="text-brand-primary">{profileData.role_display || "Client"}</span>
                  </DetailTile>
                  <DetailTile icon={profileData.is_active ? CheckCircle : AlertCircle} label="Status"
                    tone={profileData.is_active ? "good" : "bad"}>
                    <span className="inline-flex items-center gap-1.5">
                      <span className={cn("h-2 w-2 rounded-full",
                        profileData.is_active ? "bg-green-500" : "bg-red-500")} />
                      {profileData.is_active ? "Active" : "Inactive"}
                    </span>
                  </DetailTile>
                  <DetailTile icon={User} label="Username" wide>
                    <span className="font-mono text-[13px]">
                      {profileData.username || profileData.first_name || "—"}
                    </span>
                  </DetailTile>
                  {profileData.membership_number && (
                    <DetailTile icon={CreditCard} label="Membership no." wide>
                      <span className="font-mono text-[13px]">{profileData.membership_number}</span>
                    </DetailTile>
                  )}
                  {profileData.organization && (
                    <DetailTile icon={Building} label="Organization" wide>
                      {profileData.organization}
                    </DetailTile>
                  )}
                  <DetailTile icon={Calendar} label="Joined">
                    {formatDate(profileData.date_joined)}
                  </DetailTile>
                  <DetailTile icon={Clock} label="Last login"
                    hint={profileData.last_login ? formatDateTime(profileData.last_login) : undefined}>
                    {profileData.last_login ? timeAgo(profileData.last_login) : "—"}
                  </DetailTile>
                </div>
              </CardContent>
            </Card>
          </div>
        )}

        {/* Security tab */}
        {activeTab === "security" && (
          <div className="grid gap-6 lg:grid-cols-2 items-stretch">
          <Card className="h-full border border-border shadow-md">
            <CardHeader className="pb-4 bg-muted border-b border-border">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <ShieldCheck className="h-5 w-5 text-brand-primary" />Two-Factor Authentication
                  </CardTitle>
                  <CardDescription className="text-xs mt-1">
                    Require a verification code sent to your email and phone every time you log in
                  </CardDescription>
                </div>
                <Switch
                  checked={!!profileData.otp_login_enabled}
                  disabled={savingOtp}
                  onCheckedChange={handleOtpToggle}
                />
              </div>
            </CardHeader>
            <CardContent className="pt-4">
              <p className="text-sm text-muted-foreground">
                {profileData.otp_login_enabled
                  ? "Enabled — after your password, we'll text and email you a one-time code before letting you in."
                  : "Disabled — logging in only requires your password. You can turn this back on any time."}
              </p>
            </CardContent>
          </Card>

          <Card className="h-full border border-border shadow-md">
            <CardHeader className="pb-4 bg-muted border-b">
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <Lock className="h-5 w-5 text-brand-primary" />Change Password
                  </CardTitle>
                  <CardDescription className="text-xs mt-1">
                    Update your password to keep your account secure
                  </CardDescription>
                </div>
                {!isEditingPassword && (
                  <Button size="sm" variant="outline" onClick={() => setIsEditingPassword(true)}
                    className="hover:bg-brand-primary/10 hover:text-brand-primary">
                    <Edit className="h-4 w-4 mr-2" />Change
                  </Button>
                )}
              </div>
            </CardHeader>
            <CardContent className="pt-4">
              {isEditingPassword ? (
                <form onSubmit={handlePasswordUpdate} className="space-y-4">
                  <Alert className="bg-blue-50 border-blue-200">
                    <Info className="h-4 w-4 text-blue-600" />
                    <AlertDescription className="text-blue-800 text-sm">
                      Password must be at least 8 characters and include letters, numbers, and symbols.
                    </AlertDescription>
                  </Alert>
                  {[
                    { id: "current_password", label: "Current Password",     icon: Lock, key: "current" },
                    { id: "new_password",     label: "New Password",         icon: Key,  key: "new"     },
                    { id: "confirm_password", label: "Confirm New Password", icon: Key,  key: "confirm" },
                  ].map(({ id, label, icon: Icon, key }) => (
                    <div key={id} className="space-y-2">
                      <Label htmlFor={id}>{label}</Label>
                      <div className="relative">
                        <Icon className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                        <Input id={id} type={showPasswords[key] ? "text" : "password"}
                          value={passwordForm[id]}
                          onChange={(e) => setPasswordForm({ ...passwordForm, [id]: e.target.value })}
                          className="pl-10 pr-10" required />
                        <button type="button"
                          onClick={() => setShowPasswords({ ...showPasswords, [key]: !showPasswords[key] })}
                          className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-muted-foreground">
                          {showPasswords[key] ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </button>
                      </div>
                    </div>
                  ))}
                  <div className="flex gap-2 pt-2">
                    <Button type="submit" disabled={savingPassword} className="bg-brand-primary hover:bg-brand-primary/90 flex-1">
                      {savingPassword
                        ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Updating...</>
                        : <><Save    className="mr-2 h-4 w-4" />Update Password</>}
                    </Button>
                    <Button type="button" variant="outline" onClick={handleCancelPasswordEdit} disabled={savingPassword}>
                      Cancel
                    </Button>
                  </div>
                </form>
              ) : (
                <div className="py-8 text-center">
                  <Lock className="h-12 w-12 text-muted-foreground/40 mx-auto mb-3" />
                  <p className="text-sm font-medium text-muted-foreground">Password is secure</p>
                  <p className="text-xs text-muted-foreground mt-1">Click "Change" to update your password</p>
                </div>
              )}
            </CardContent>
          </Card>
          </div>
        )}

        {/* Activity tab */}
        {activeTab === "activity" && (
          <Card className="border border-border shadow-md">
            <CardHeader className="pb-4 bg-muted border-b">
              <CardTitle className="flex items-center gap-2 text-base">
                <Clock className="h-5 w-5 text-brand-primary" />Recent Activity
              </CardTitle>
              <CardDescription className="text-xs mt-1">
                Your recent account activities and login history
              </CardDescription>
            </CardHeader>
            <CardContent className="pt-4">
              <div className="text-center py-12">
                <Clock className="h-12 w-12 text-muted-foreground/40 mx-auto mb-3" />
                <p className="text-sm font-medium text-muted-foreground">No recent activity</p>
                <p className="text-xs text-muted-foreground mt-1">Activity logs will appear here once available</p>
              </div>
            </CardContent>
          </Card>
        )}

      </div>

      <AlertDialog open={confirmDisableOtp} onOpenChange={setConfirmDisableOtp}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Disable two-factor authentication?</AlertDialogTitle>
            <AlertDialogDescription>
              You'll only need your password to log in from now on. You can turn this back on
              any time from this page.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => applyOtpChange(false)}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            >
              Disable
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
};

export default ProfilePage;