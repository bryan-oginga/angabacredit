import { apiErrorMessage } from "@/utils/apiError";
import React, { useState, useEffect } from "react";
import { usePhoneExample } from "@/hooks/usePhoneExample";
import { useForm, Controller } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import StaffService from "@/services/api/StaffService";
import DepartmentSelect from "@/components/hrm/DepartmentSelect";
import BranchService from "@/services/api/BranchService";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  User,
  Mail,
  Phone,
  Briefcase,
  Building,
  CheckCircle,
  AlertCircle,
  Loader2,
  X,
  Shield,
  ShieldCheck,
  UserCog,
  ChevronRight,
  ChevronLeft,
  ArrowLeft,
  KeyRound,
  IdCard,
  CalendarDays,
  MapPin,
  FileText,
  Upload,
  Camera,
  Hash,
  Map as MapIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import PermissionMatrix from "./PermissionMatrix";
import CopyPermissionsFrom from "./CopyPermissionsFrom";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import useRegistrationSettings from "@/hooks/useRegistrationSettings";
import useAddressOptions from "@/hooks/useAddressOptions";
import AddressLevelInput from "@/components/members/AddressLevelInput";

const LEVEL_KEYS = ["district", "county", "sub_county", "parish", "village"];

const STEPS = [
  { id: 1, name: "Personal Info", icon: User },
  { id: 2, name: "Contact & Address", icon: Phone },
  { id: 3, name: "Role & Department", icon: UserCog },
  { id: 4, name: "Permissions", icon: KeyRound },
  { id: 5, name: "Photo & ID", icon: IdCard },
];

const BRANCH_SCOPED_ROLES = ["branch_manager", "loan_officer", "agent"];
// Covers every branch; a home branch is optional ("All branches" = none).
const ALL_BRANCH_VALUE = "all";

const ROLE_OPTIONS = [
  { value: "business_admin", label: "Business Admin", icon: Shield, className: "text-brand-primary" },
  { value: "credit_admin", label: "Credit Admin", icon: ShieldCheck, className: "text-emerald-600" },
  { value: "branch_manager", label: "Branch Manager", icon: Building, className: "text-blue-600" },
  { value: "loan_officer", label: "Loan Officer", icon: Briefcase, className: "text-green-600" },
  { value: "agent", label: "Field Agent", icon: MapPin, className: "text-brand-primary" },
  { value: "auditor", label: "Auditor", icon: UserCog, className: "text-orange-600" },
  { value: "investor", label: "Investor", icon: User, className: "text-teal-600" },
];

// Shown (read-only) before saving and sent with the form, so the number on
// screen is the one the staff member gets. Same format as the backend's
// generate_employee_id.
const newEmployeeId = () => {
  const bytes = crypto.getRandomValues(new Uint8Array(3));
  return "EMP-" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("").toUpperCase();
};

// Latest date of birth that makes someone 18 today.
const maxBirthDate = () => {
  const d = new Date();
  d.setFullYear(d.getFullYear() - 18);
  return d.toISOString().slice(0, 10);
};

const isPdf = (fileOrUrl) =>
  typeof fileOrUrl === "string"
    ? /\.pdf($|\?)/i.test(fileOrUrl)
    : fileOrUrl?.type === "application/pdf";

function FieldError({ error }) {
  if (!error) return null;
  return (
    <p className="text-sm text-red-600 flex items-center gap-1">
      <AlertCircle className="h-3 w-3" />
      {error.message}
    </p>
  );
}

/**
 * One upload tile — a photo or an ID side. Shows the picked file (or the
 * one already on file when editing) and lets it be replaced or cleared.
 */
function UploadTile({ label, hint, icon: Icon, accept, file, existingUrl, onPick, onClear, round = false }) {
  const [preview, setPreview] = useState(null);

  useEffect(() => {
    if (!file || isPdf(file)) {
      setPreview(null);
      return undefined;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const shownUrl = preview || (!file && existingUrl && !isPdf(existingUrl) ? existingUrl : null);
  const showsPdf = file ? isPdf(file) : existingUrl && isPdf(existingUrl);
  const hasSomething = Boolean(file || existingUrl);

  return (
    <div className="flex flex-col rounded-xl border border-border bg-card p-3">
      <div className="mb-2 flex items-center justify-between">
        <p className="text-sm font-medium text-foreground">{label}</p>
        {file && (
          <button
            type="button"
            onClick={onClear}
            className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            aria-label={`Remove ${label}`}
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      <label
        className={cn(
          "group relative flex cursor-pointer flex-col items-center justify-center overflow-hidden border-2 border-dashed transition-colors",
          // flex-1 would stretch the circle to the row's height and turn it into an oval
          round ? "m-auto aspect-square h-32 w-32 shrink-0 rounded-full" : "flex-1 aspect-[1.6] w-full rounded-lg",
          hasSomething ? "border-transparent bg-muted" : "border-border bg-muted/40 hover:border-brand-primary/40 hover:bg-brand-primary/5",
        )}
      >
        {shownUrl ? (
          <img src={shownUrl} alt={label} className="h-full w-full object-cover" />
        ) : showsPdf ? (
          <div className="flex flex-col items-center gap-1 text-muted-foreground">
            <FileText className="h-8 w-8" />
            <span className="max-w-[90%] truncate text-xs">{file ? file.name : "PDF on file"}</span>
          </div>
        ) : (
          <div className="flex flex-col items-center gap-1.5 px-3 text-center text-muted-foreground">
            <Icon className="h-7 w-7" />
            <span className="text-xs font-medium">Click to upload</span>
          </div>
        )}
        {hasSomething && (
          <span className="absolute inset-x-0 bottom-0 flex items-center justify-center gap-1 bg-black/55 py-1 text-[11px] font-medium text-white opacity-0 transition-opacity group-hover:opacity-100">
            <Upload className="h-3 w-3" /> Replace
          </span>
        )}
        <input
          type="file"
          accept={accept}
          className="hidden"
          onChange={(e) => {
            const picked = e.target.files?.[0];
            if (picked) onPick(picked);
            e.target.value = "";
          }}
        />
      </label>
      <p className="mt-2 text-center text-[11px] text-muted-foreground">{hint}</p>
    </div>
  );
}

/**
 * Add / edit staff wizard. `staffId` set = edit mode (loads the staff
 * member and saves with PUT); otherwise creates a new staff account.
 * Suspending isn't part of this form — it's on the staff detail page.
 */
export default function StaffForm({ staffId = null }) {
  const phoneExample = usePhoneExample();
  const isEdit = Boolean(staffId);
  const navigate = useNavigate();
  const { isFeatureEnabled } = useFeatures();
  const multiBranchEnabled = isFeatureEnabled("multi_branch");

  const { register, handleSubmit, control, watch, getValues, setValue, setError, clearErrors, reset, formState: { errors }, trigger } = useForm();
  const selectedRole = watch("user_type");
  // Countries with address levels (Uganda: district to cell) ask for them, as on clients; others ask for the town.
  const { countryCode } = useLocalization();
  const { levels } = useRegistrationSettings();
  const address = useAddressOptions({ country: countryCode, control, setValue, keys: levels.map((l) => l.key) });
  const selectedBranch = watch("branch");
  const isAdminRole = selectedRole === "business_admin";
  const branchRequired = multiBranchEnabled && BRANCH_SCOPED_ROLES.includes(selectedRole);
  const [employeeId] = useState(() => (isEdit ? null : newEmployeeId()));

  const [loading, setLoading] = useState(false);
  const [fetchLoading, setFetchLoading] = useState(isEdit);
  const [checkingAvailability, setCheckingAvailability] = useState(false);
  const [toast, setToast] = useState(null);
  const [currentStep, setCurrentStep] = useState(1);
  const [branches, setBranches] = useState([]);
  const [staffData, setStaffData] = useState(null);

  const [permOptions, setPermOptions] = useState({ modules: [], admin_only: [], role_defaults: {} });
  const [permissions, setPermissions] = useState({});
  const [adminRestrictions, setAdminRestrictions] = useState([]);
  const lastRoleForPermsRef = React.useRef(null);

  const [files, setFiles] = useState({ profile_picture: null, id_document_front: null, id_document_back: null });
  const setFile = (key, file) => setFiles((prev) => ({ ...prev, [key]: file }));

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  useEffect(() => {
    if (!multiBranchEnabled) return;
    BranchService.listBranches()
      .then((data) => setBranches(data?.results ?? data ?? []))
      .catch((err) => console.error("Could not load branches", err));
  }, [multiBranchEnabled]);

  useEffect(() => {
    StaffService.getPermissionOptions()
      .then((data) => {
        setPermOptions(data);
        // A new admin starts without the opt-in rights (payroll); editing loads theirs.
        if (!isEdit) setAdminRestrictions(data?.new_admin_restrictions || []);
      })
      .catch((err) => console.error("Could not load permission options", err));
  }, [isEdit]);

  useEffect(() => {
    if (!isEdit) return;
    setFetchLoading(true);
    StaffService.getStaff(staffId)
      .then((data) => {
        setStaffData(data);
        reset({
          first_name: data.first_name || "",
          middle_name: data.middle_name || "",
          last_name: data.last_name || "",
          id_number: data.id_number || "",
          date_of_birth: data.date_of_birth || "",
          phone_number: data.phone_number || "",
          email: data.email || "",
          town: data.town || "",
          landmark: data.landmark || "",
          ...Object.fromEntries(LEVEL_KEYS.map((k) => [k, data[k] || ""])),
          user_type: data.role || "",
          branch: data.branch ? String(data.branch) : (data.role === "credit_admin" ? ALL_BRANCH_VALUE : ""),
          job_title: data.job_title || "",
          department: data.department || "",
        });
        setPermissions(data.permissions || {});
        setAdminRestrictions(data.admin_restrictions || []);
        // Their saved permissions stand until the role is actually changed.
        lastRoleForPermsRef.current = data.role;
      })
      .catch((err) => {
        console.error("Failed to load staff data:", err.response?.data || err.message);
        showToast("error", err.response?.data?.detail || "Failed to load staff details");
        setTimeout(() => navigate("/staff"), 2000);
      })
      .finally(() => setFetchLoading(false));
  }, [staffId]);

  // Business admins see every branch, so they're never assigned one; anyone
  // else starts on the Main Branch unless another is picked.
  useEffect(() => {
    if (!multiBranchEnabled || !selectedRole) return;
    if (isAdminRole) {
      if (selectedBranch) setValue("branch", "");
      return;
    }
    if (selectedRole === "credit_admin") {
      if (!selectedBranch) setValue("branch", ALL_BRANCH_VALUE);
      return;
    }
    if (selectedBranch === ALL_BRANCH_VALUE) setValue("branch", "");
    const main = branches.find((b) => b.is_main);
    if ((!selectedBranch || selectedBranch === ALL_BRANCH_VALUE) && main) setValue("branch", String(main.id));
  }, [selectedRole, branches]);

  // Pre-fill the permissions from the role's defaults whenever the role
  // changes (including the first time it's set on a new staff member) —
  // they can still be customised afterwards.
  useEffect(() => {
    if (!selectedRole || lastRoleForPermsRef.current === selectedRole) return;
    const defaults = permOptions.role_defaults?.[selectedRole];
    if (!defaults && selectedRole !== "business_admin") return; // options not loaded yet
    lastRoleForPermsRef.current = selectedRole;
    setPermissions({ ...(defaults || {}) });
  }, [selectedRole, permOptions]);

  const checkContactAvailability = async () => {
    const phone_number = getValues("phone_number");
    const email = getValues("email");
    if (!phone_number && !email) return true;

    setCheckingAvailability(true);
    try {
      const result = await StaffService.checkAvailability({ phone_number, email });
      clearErrors(["phone_number", "email"]);
      if (!result.available) {
        Object.entries(result.errors || {}).forEach(([field, message]) => {
          setError(field, { type: "manual", message });
        });
        return false;
      }
      return true;
    } catch (err) {
      console.error(err);
      showToast("error", apiErrorMessage(err, "Could not verify phone/email availability. Please try again."));
      return false;
    } finally {
      setCheckingAvailability(false);
    }
  };

  const validateStep = async (step) => {
    const fields = {
      1: ["first_name", "last_name", "id_number", "date_of_birth"],
      2: ["phone_number", "email", "town", "landmark", ...LEVEL_KEYS],
      3: branchRequired ? ["user_type", "job_title", "branch"] : ["user_type", "job_title"],
    }[step];
    if (!fields) return true;
    if (!(await trigger(fields))) return false;
    // New staff only — the edit form's own phone/email is already "taken" by them.
    if (step === 2 && !isEdit) return checkContactAvailability();
    return true;
  };

  const handleNext = async (e) => {
    e.preventDefault();
    if (await validateStep(currentStep)) {
      setCurrentStep((prev) => Math.min(prev + 1, STEPS.length));
    }
  };

  const handlePrevious = () => setCurrentStep((prev) => Math.max(prev - 1, 1));

  // Clicking a step: back is always allowed; forward checks each step on the
  // way and stops at the first one with a problem, so nothing is skipped.
  const goToStep = async (target) => {
    if (target === currentStep || loading || checkingAvailability) return;
    if (target < currentStep) return setCurrentStep(target);
    for (let step = currentStep; step < target; step += 1) {
      if (!(await validateStep(step))) return setCurrentStep(step);
    }
    setCurrentStep(target);
  };

  const goToFieldStep = (field) => {
    const step = {
      first_name: 1, middle_name: 1, last_name: 1, id_number: 1, date_of_birth: 1, employee_id: 1,
      phone_number: 2, email: 2, town: 2, landmark: 2, district: 2, county: 2, sub_county: 2, parish: 2, village: 2,
      role: 3, branch: 3, job_title: 3, department: 3,
      permissions: 4,
    }[field];
    if (step) setCurrentStep(step);
  };

  const onSubmit = async (data) => {
    setLoading(true);
    try {
      const formData = new FormData();
      formData.append("first_name", data.first_name);
      formData.append("middle_name", data.middle_name || "");
      formData.append("last_name", data.last_name);
      formData.append("id_number", data.id_number || "");
      formData.append("date_of_birth", data.date_of_birth || "");
      formData.append("phone_number", data.phone_number);
      formData.append("email", data.email || "");
      formData.append("town", data.town || "");
      formData.append("landmark", data.landmark || "");
      LEVEL_KEYS.forEach((k) => formData.append(k, data[k] || ""));
      formData.append("role", data.user_type);
      // Admins and all-branch credit admins have no branch; on an edit, send it
      // empty so a branch they had before is cleared.
      const noBranch = data.user_type === "business_admin" || data.branch === ALL_BRANCH_VALUE;
      if (data.branch && !noBranch) formData.append("branch", data.branch);
      else if (isEdit && noBranch) formData.append("branch", "");
      if (employeeId) formData.append("employee_id", employeeId);
      formData.append("job_title", data.job_title);
      formData.append("department", data.department || "");
      formData.append("permissions", JSON.stringify(permissions));
      if (data.user_type === "business_admin") formData.append("admin_restrictions", JSON.stringify(adminRestrictions));
      Object.entries(files).forEach(([key, file]) => {
        if (file) formData.append(key, file);
      });

      if (isEdit) {
        await StaffService.updateStaff(staffId, formData);
        showToast("success", "Staff member updated successfully!");
        setTimeout(() => navigate(`/staff/${staffId}/detail`), 1500);
      } else {
        await StaffService.addStaff(formData);
        showToast("success", "Staff member added successfully! Login credentials have been sent to the new staff member.");
        setTimeout(() => navigate("/staff"), 2000);
      }
    } catch (err) {
      console.error(err);
      const fieldErrors = err.response?.data;
      let errorMsg = fieldErrors?.detail || fieldErrors?.message || (isEdit ? "Failed to update staff member" : "Failed to add staff member");

      if (fieldErrors && typeof fieldErrors === "object" && !fieldErrors.detail && !fieldErrors.message) {
        const entries = Object.entries(fieldErrors);
        entries.forEach(([field, msg]) => {
          if (field in (getValues() || {})) setError(field, { type: "manual", message: [].concat(msg)[0] });
        });
        if (entries.length) {
          const [field, msg] = entries[0];
          errorMsg = [].concat(msg)[0];
          goToFieldStep(field);
        }
      }
      showToast("error", errorMsg);
    } finally {
      setLoading(false);
    }
  };

  if (fetchLoading) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading staff details...</span>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-muted/40 p-4 sm:p-6">
      {/* Toast */}
      {toast && (
        <div className="fixed top-4 right-4 z-[100] animate-in slide-in-from-top-5">
          <Alert className={`${
            toast.type === "success"
              ? "bg-green-50 border-green-200"
              : "bg-red-50 border-red-200"
          } shadow-lg max-w-md`}>
            <div className="flex items-center gap-3">
              {toast.type === "success" ? (
                <CheckCircle className="h-5 w-5 text-green-600" />
              ) : (
                <AlertCircle className="h-5 w-5 text-red-600" />
              )}
              <AlertDescription className={toast.type === "success" ? "text-green-800" : "text-red-800"}>
                {toast.message}
              </AlertDescription>
              <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="ml-auto h-6 w-6 p-0">
                <X className="h-4 w-4" />
              </Button>
            </div>
          </Alert>
        </div>
      )}

      <div className="max-w-4xl mx-auto space-y-6">
        {/* Header */}
        <div className="flex items-center gap-4">
          {isEdit && (
            <Button variant="ghost" size="sm" onClick={() => navigate(`/staff/${staffId}/detail`)}>
              <ArrowLeft className="h-4 w-4 mr-2" />
              Back
            </Button>
          )}
          <div>
            <h1 className="text-3xl font-bold tracking-tight">
              {isEdit ? "Update Staff Member" : "Add Staff Member"}
            </h1>
            <p className="text-muted-foreground mt-1">
              {isEdit
                ? `Edit ${staffData?.full_name || "this staff member"}'s details, role and permissions`
                : "Create a new staff account with role and permissions"}
            </p>
          </div>
        </div>

        {/* Progress Steps */}
        <Card>
          <CardContent className="pt-6">
            <div className="flex items-start">
              {STEPS.map((step, index) => {
                const StepIcon = step.icon;
                const isActive = currentStep === step.id;
                const isCompleted = currentStep > step.id;
                return (
                  <React.Fragment key={step.id}>
                    <button
                      type="button"
                      onClick={() => goToStep(step.id)}
                      aria-current={isActive ? "step" : undefined}
                      className={cn("group flex w-16 shrink-0 flex-col items-center sm:w-24", !isActive && "cursor-pointer")}
                    >
                      <div className={cn(
                        "flex h-10 w-10 items-center justify-center rounded-full border-2 transition-all",
                        isActive && "border-brand-primary bg-brand-primary text-white",
                        isCompleted && "border-brand-primary bg-brand-primary text-white",
                        !isActive && !isCompleted && "border-border bg-card text-muted-foreground group-hover:border-brand-primary group-hover:text-brand-primary",
                      )}>
                        {isCompleted ? <CheckCircle className="h-5 w-5" /> : <StepIcon className="h-5 w-5" />}
                      </div>
                      <span className={cn(
                        "mt-2 text-center text-[11px] font-medium leading-tight sm:text-xs",
                        isActive && "text-foreground",
                        isCompleted && "text-brand-primary",
                        !isActive && !isCompleted && "text-muted-foreground",
                      )}>
                        {step.name}
                      </span>
                    </button>
                    {index < STEPS.length - 1 && (
                      <div className={cn(
                        "mt-5 h-0.5 flex-1 rounded-full transition-all",
                        currentStep > step.id ? "bg-brand-primary" : "bg-muted",
                      )} />
                    )}
                  </React.Fragment>
                );
              })}
            </div>
          </CardContent>
        </Card>

        <form onSubmit={handleSubmit(onSubmit)} className="relative space-y-6">
          {/* Step 1: Personal Information */}
          {currentStep === 1 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <User className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
                  Personal Information
                </CardTitle>
                <CardDescription>As shown on their national ID or passport</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="grid gap-6 sm:grid-cols-3">
                  <div className="space-y-2">
                    <Label htmlFor="first_name">
                      First Name <span className="text-red-500">*</span>
                    </Label>
                    <Input
                      id="first_name"
                      placeholder="John"
                      {...register("first_name", { required: "First name is required" })}
                      className={errors.first_name ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.first_name} />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="middle_name">Middle Name</Label>
                    <Input id="middle_name" placeholder="Optional" {...register("middle_name")} />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="last_name">
                      Last Name <span className="text-red-500">*</span>
                    </Label>
                    <Input
                      id="last_name"
                      placeholder="Doe"
                      {...register("last_name", { required: "Last name is required" })}
                      className={errors.last_name ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.last_name} />
                  </div>
                </div>

                <div className="mt-6 grid gap-6 sm:grid-cols-3">
                  <div className="space-y-2">
                    <Label htmlFor="employee_id" className="flex items-center gap-2">
                      <Hash className="h-4 w-4" />
                      Staff No.
                    </Label>
                    <Input
                      id="employee_id"
                      value={employeeId || staffData?.employee_id || ""}
                      readOnly
                      tabIndex={-1}
                      className="bg-muted font-mono text-muted-foreground cursor-not-allowed focus-visible:ring-0"
                    />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="id_number" className="flex items-center gap-2">
                      <IdCard className="h-4 w-4" />
                      National ID / Passport No.
                    </Label>
                    <Input
                      id="id_number"
                      placeholder="e.g. 12345678"
                      {...register("id_number", {
                        maxLength: { value: 30, message: "ID number is too long" },
                        pattern: { value: /^[A-Za-z0-9-]*$/, message: "Letters, numbers and dashes only" },
                      })}
                      className={errors.id_number ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.id_number} />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="date_of_birth" className="flex items-center gap-2">
                      <CalendarDays className="h-4 w-4" />
                      Date of Birth
                    </Label>
                    <Input
                      id="date_of_birth"
                      type="date"
                      max={maxBirthDate()}
                      {...register("date_of_birth", {
                        validate: (v) => !v || v <= maxBirthDate() || "Staff must be at least 18 years old",
                      })}
                      className={errors.date_of_birth ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.date_of_birth} />
                  </div>
                </div>
              </CardContent>
            </Card>
          )}

          {/* Step 2: Contact & Address */}
          {currentStep === 2 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Mail className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
                  Contact & Address
                </CardTitle>
                <CardDescription>Login details are sent to this phone number and email</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="grid gap-6 sm:grid-cols-2">
                  <div className="space-y-2">
                    <Label htmlFor="phone_number" className="flex items-center gap-2">
                      <Phone className="h-4 w-4" />
                      Phone Number <span className="text-red-500">*</span>
                    </Label>
                    <Input
                      id="phone_number"
                      type="tel"
                      placeholder={phoneExample}
                      {...register("phone_number", { required: "Phone number is required" })}
                      className={errors.phone_number ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.phone_number} />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="email" className="flex items-center gap-2">
                      <Mail className="h-4 w-4" />
                      Email Address
                    </Label>
                    <Input
                      id="email"
                      type="email"
                      placeholder="john.doe@example.com"
                      {...register("email")}
                      className={errors.email ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.email} />
                  </div>
                  {levels.map((l) => (
                    <div key={l.key} className="space-y-2">
                      <Label className="flex items-center gap-2">
                        <MapIcon className="h-4 w-4" />
                        {l.label}
                      </Label>
                      <AddressLevelInput level={l} address={address} className={errors[l.key] ? "border-red-500" : ""}
                        field={register(l.key, { maxLength: { value: 100, message: "Too long" } })} />
                      <FieldError error={errors[l.key]} />
                    </div>
                  ))}
                  {!levels.length && <div className="space-y-2">
                    <Label htmlFor="town" className="flex items-center gap-2">
                      <MapIcon className="h-4 w-4" />
                      Town
                    </Label>
                    <Input
                      id="town"
                      placeholder="Town or estate"
                      {...register("town", { maxLength: { value: 100, message: "Too long" } })}
                      className={errors.town ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.town} />
                  </div>}
                  <div className="space-y-2">
                    <Label htmlFor="landmark" className="flex items-center gap-2">
                      <MapPin className="h-4 w-4" />
                      Landmark
                    </Label>
                    <Input
                      id="landmark"
                      placeholder="e.g. Opposite City Mall"
                      {...register("landmark", { maxLength: { value: 150, message: "Too long" } })}
                      className={errors.landmark ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.landmark} />
                  </div>
                </div>
              </CardContent>
            </Card>
          )}

          {/* Step 3: Role & Department */}
          {currentStep === 3 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <UserCog className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
                  Role & Department
                </CardTitle>
                <CardDescription>
                  The role sets their starting permissions. You can adjust them in the next step.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="grid gap-6 sm:grid-cols-2">
                  <div className="space-y-2">
                    <Label htmlFor="user_type">
                      Staff Role <span className="text-red-500">*</span>
                    </Label>
                    <Controller
                      name="user_type"
                      control={control}
                      rules={{ required: "Role is required" }}
                      render={({ field }) => (
                        <Select onValueChange={field.onChange} value={field.value}>
                          <SelectTrigger className={errors.user_type ? "border-red-500" : ""}>
                            <SelectValue placeholder="Select role" />
                          </SelectTrigger>
                          <SelectContent>
                            {ROLE_OPTIONS.map(({ value, label, icon: Icon, className }) => {
                              // Making someone an admin needs "Manage other admins".
                              const locked = value === "business_admin" && !permOptions.can_manage_admins
                                && staffData?.role !== "business_admin";
                              return (
                                <SelectItem key={value} value={value} disabled={locked}>
                                  <div className="flex items-center gap-2">
                                    <Icon className={cn("h-4 w-4", className)} />
                                    <span>{label}</span>
                                    {locked && <span className="text-xs text-muted-foreground">(needs "Manage other admins")</span>}
                                  </div>
                                </SelectItem>
                              );
                            })}
                          </SelectContent>
                        </Select>
                      )}
                    />
                    <FieldError error={errors.user_type} />
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="branch" className="flex items-center gap-2">
                      Branch {branchRequired && <span className="text-red-500">*</span>}
                    </Label>
                    {multiBranchEnabled && !isAdminRole ? (
                      <Controller
                        name="branch"
                        control={control}
                        rules={branchRequired ? { required: "Branch is required for this role" } : undefined}
                        render={({ field }) => (
                          <Select onValueChange={field.onChange} value={field.value}>
                            <SelectTrigger className={errors.branch ? "border-red-500" : ""}>
                              <SelectValue placeholder="Main Branch" />
                            </SelectTrigger>
                            <SelectContent>
                              {selectedRole === "credit_admin" && (
                                <SelectItem value={ALL_BRANCH_VALUE}>
                                  <div className="flex items-center gap-2">
                                    <Building className="h-4 w-4 text-brand-primary" />
                                    <span>All branches</span>
                                  </div>
                                </SelectItem>
                              )}
                              {branches.map((b) => (
                                <SelectItem key={b.id} value={String(b.id)}>
                                  <div className="flex items-center gap-2">
                                    <Building className="h-4 w-4 text-brand-primary" />
                                    <span>{b.name}</span>
                                    {b.is_main && <span className="text-xs text-muted-foreground">(main)</span>}
                                  </div>
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                        )}
                      />
                    ) : (
                      // No choice to make: admins cover every branch, and without
                      // multi-branch everyone works from the one (main) branch.
                      <Input
                        id="branch"
                        value={isAdminRole ? "All branches" : "Main Branch"}
                        readOnly
                        tabIndex={-1}
                        className="bg-muted text-muted-foreground cursor-not-allowed focus-visible:ring-0"
                      />
                    )}
                    <FieldError error={errors.branch} />
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="job_title" className="flex items-center gap-2">
                      <Briefcase className="h-4 w-4" />
                      Job Title <span className="text-red-500">*</span>
                    </Label>
                    <Input
                      id="job_title"
                      placeholder="e.g. Senior Loan Officer"
                      {...register("job_title", { required: "Job title is required" })}
                      className={errors.job_title ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.job_title} />
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="department" className="flex items-center gap-2">
                      <Building className="h-4 w-4" />
                      Department
                    </Label>
                    <Controller
                      name="department"
                      control={control}
                      render={({ field }) => <DepartmentSelect id="department" value={field.value} onChange={field.onChange} />}
                    />
                  </div>
                </div>
              </CardContent>
            </Card>
          )}

          {/* Step 4: Permissions */}
          {currentStep === 4 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <KeyRound className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
                  Permissions
                </CardTitle>
                <CardDescription>
                  Pre-filled from the {ROLE_OPTIONS.find((r) => r.value === selectedRole)?.label || "selected"} role.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {selectedRole !== "business_admin" && (
                  <CopyPermissionsFrom
                    excludeId={staffId}
                    onCopy={(perms, name) => {
                      setPermissions({ ...perms });
                      showToast("success", `Copied ${name}'s permissions. You can still adjust them below.`);
                    }}
                    onError={(msg) => showToast("error", msg)}
                  />
                )}
                <PermissionMatrix
                  value={permissions}
                  onChange={setPermissions}
                  options={permOptions}
                  role={selectedRole}
                  isFeatureEnabled={isFeatureEnabled}
                  adminRestrictions={adminRestrictions}
                  onAdminRestrictionsChange={setAdminRestrictions}
                  canEditAdminRights={isEdit ? !!staffData?.can_edit_admin_rights : !!permOptions.can_manage_admins}
                  adminRightsNote={staffData?.is_self
                    ? "You can't change your own admin rights. Another admin who can manage admins has to."
                    : "Only an admin with the \"Manage other admins\" right can change these."}
                />
              </CardContent>
            </Card>
          )}

          {/* Step 5: Photo & ID */}
          {currentStep === 5 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <IdCard className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
                  Photo & ID Documents
                </CardTitle>
                <CardDescription>
                  Optional. You can add these later.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="grid gap-4 sm:grid-cols-3">
                  <UploadTile
                    label="Profile photo"
                    hint="Square image, at least 400×400px"
                    icon={Camera}
                    accept="image/*"
                    round
                    file={files.profile_picture}
                    existingUrl={staffData?.profile_picture}
                    onPick={(f) => setFile("profile_picture", f)}
                    onClear={() => setFile("profile_picture", null)}
                  />
                  <UploadTile
                    label="ID front"
                    hint="JPG, PNG or PDF"
                    icon={IdCard}
                    accept="image/jpeg,image/png,application/pdf"
                    file={files.id_document_front}
                    existingUrl={staffData?.id_document_front}
                    onPick={(f) => setFile("id_document_front", f)}
                    onClear={() => setFile("id_document_front", null)}
                  />
                  <UploadTile
                    label="ID back"
                    hint="JPG, PNG or PDF"
                    icon={IdCard}
                    accept="image/jpeg,image/png,application/pdf"
                    file={files.id_document_back}
                    existingUrl={staffData?.id_document_back}
                    onPick={(f) => setFile("id_document_back", f)}
                    onClear={() => setFile("id_document_back", null)}
                  />
                </div>
              </CardContent>
            </Card>
          )}

          {/* Navigation Buttons */}
          <div className="flex gap-4 justify-between">
            <Button
              type="button"
              variant="outline"
              onClick={() => navigate(isEdit ? `/staff/${staffId}/detail` : "/staff")}
              disabled={loading}
            >
              Cancel
            </Button>

            <div className="flex gap-3">
              {currentStep > 1 && (
                <Button type="button" variant="outline" onClick={handlePrevious} disabled={loading}>
                  <ChevronLeft className="mr-2 h-4 w-4" />
                  Previous
                </Button>
              )}

              {currentStep < STEPS.length ? (
                <Button type="button" onClick={handleNext} disabled={loading || checkingAvailability}>
                  {checkingAvailability ? (
                    <>
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      Checking...
                    </>
                  ) : (
                    <>
                      Next
                      <ChevronRight className="ml-2 h-4 w-4" />
                    </>
                  )}
                </Button>
              ) : (
                <Button type="submit" disabled={loading} className="min-w-[150px]">
                  {loading ? (
                    <>
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      {isEdit ? "Saving..." : "Adding..."}
                    </>
                  ) : (
                    <>
                      <CheckCircle className="mr-2 h-4 w-4" />
                      {isEdit ? "Save Changes" : "Add Staff"}
                    </>
                  )}
                </Button>
              )}
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
