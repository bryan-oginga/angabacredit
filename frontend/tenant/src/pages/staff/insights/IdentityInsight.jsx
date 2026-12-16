import React, { useState } from "react";
import { useForm } from "react-hook-form";
import InsightsService from "@/services/api/InsightsService";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import {
  Upload,
  FileText,
  Loader2,
  CheckCircle,
  AlertCircle,
  X,
  Sparkles,
  Shield,
  Eye,
  AlertTriangle,
  Scan,
  IdCard,
  CheckCircle2,
  XCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";

const IdentityInsight = () => {
  const { handleSubmit, reset } = useForm();
  
  const [file, setFile] = useState(null);
  const [filePreview, setFilePreview] = useState(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [analysis, setAnalysis] = useState(null);
  const [toast, setToast] = useState(null);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  const handleFileChange = (e) => {
    const selectedFile = e.target.files[0];
    if (selectedFile) {
      // Validate file type
      const validTypes = ['image/jpeg', 'image/png', 'image/jpg', 'application/pdf'];
      if (!validTypes.includes(selectedFile.type)) {
        showToast('error', 'Please upload an image or PDF file');
        return;
      }

      setFile(selectedFile);

      // Create preview for images
      if (selectedFile.type.startsWith('image/')) {
        const reader = new FileReader();
        reader.onloadend = () => setFilePreview(reader.result);
        reader.readAsDataURL(selectedFile);
      } else {
        setFilePreview(null);
      }
    }
  };

  const removeFile = () => {
    setFile(null);
    setFilePreview(null);
  };

  const onSubmit = async () => {
    if (!file) {
      showToast('error', 'Please upload an identity document');
      return;
    }

    setAnalyzing(true);
    try {
      const result = await InsightsService.analyzeIdentity(file);
      setAnalysis(result);
      showToast("success", "Identity verification completed");
    } catch (err) {
      const msg = err.response?.data?.error || err.message || "Verification failed. Please try again.";
      showToast("error", msg);
    } finally {
      setAnalyzing(false);
    }
  };

  const getAuthenticityColor = (score) => {
    if (score >= 80) return { bg: 'bg-green-500', text: 'text-green-700', label: 'Authentic', border: 'border-green-200' };
    if (score >= 60) return { bg: 'bg-amber-500', text: 'text-amber-700', label: 'Questionable', border: 'border-amber-200' };
    return { bg: 'bg-red-500', text: 'text-red-700', label: 'Tampered', border: 'border-red-200' };
  };

  const handleReset = () => {
    setFile(null);
    setFilePreview(null);
    setAnalysis(null);
    reset();
  };

  return (
    <div className="min-h-screen bg-background p-6">
      {/* Toast */}
      {toast && (
        <div className="fixed top-4 right-4 z-[100]">
          <Alert className={cn(
            "flex items-center gap-3 shadow-lg max-w-md border",
            toast.type === "success" ? "bg-green-50 border-green-200" : "bg-red-50 border-red-200"
          )}>
            {toast.type === "success"
              ? <CheckCircle className="h-5 w-5 text-green-600 shrink-0" />
              : <AlertCircle className="h-5 w-5 text-red-600 shrink-0" />}
            <AlertDescription className={toast.type === "success" ? "text-green-800" : "text-red-800"}>
              {toast.message}
            </AlertDescription>
            <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="ml-auto h-6 w-6 p-0">
              <X className="h-4 w-4" />
            </Button>
          </Alert>
        </div>
      )}

      <div className="max-w-5xl mx-auto space-y-5">
        {/* Header */}
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-2">
            Identity Insight (AI-Powered)
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Upload an identity document for AI-powered tamper detection and authenticity verification
          </p>
        </div>

        {!analysis ? (
          /* ── Upload Form ── */
          <Card className="border border-border">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Upload className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                Upload Identity Document
              </CardTitle>
              <CardDescription className="text-xs">
                Upload a clear image or PDF of the identity document (National ID, Passport, etc.)
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
                {/* File Upload */}
                <div className="space-y-2">
                  <div className="text-sm font-medium">Document Image</div>
                  {file ? (
                    <div className="space-y-3">
                      {/* Preview if image */}
                      {filePreview && (
                        <div className="relative rounded-lg border-2 border-brand-primary/20 overflow-hidden">
                          <img
                            src={filePreview}
                            alt="ID Preview"
                            className="w-full h-64 object-contain bg-muted"
                          />
                        </div>
                      )}

                      {/* File info card */}
                      <div className="p-4 border border-brand-primary/20 rounded-lg bg-brand-primary/5">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-3">
                            <FileText className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
                            <div>
                              <p className="text-sm font-medium text-foreground">{file.name}</p>
                              <p className="text-xs text-muted-foreground">{(file.size / 1024).toFixed(1)} KB</p>
                            </div>
                          </div>
                          <Button type="button" variant="ghost" size="sm" onClick={removeFile}>
                            <X className="h-4 w-4 text-muted-foreground" />
                          </Button>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <label className="flex flex-col items-center justify-center h-48 border-2 border-dashed border-border rounded-lg cursor-pointer hover:border-brand-primary/40 hover:bg-brand-primary/3 transition-colors">
                      <IdCard className="h-12 w-12 text-muted-foreground mb-2" />
                      <span className="text-sm text-muted-foreground">Click to upload ID document</span>
                      <span className="text-xs text-muted-foreground">JPG, PNG, PDF – max 10 MB</span>
                      <input
                        type="file"
                        className="hidden"
                        accept="image/jpeg,image/png,image/jpg,application/pdf"
                        onChange={handleFileChange}
                      />
                    </label>
                  )}
                </div>

                {/* Info Alert */}
                <Alert className="bg-blue-50 border-blue-200">
                  <Shield className="h-4 w-4 text-blue-600" />
                  <AlertDescription className="text-blue-800 text-xs">
                    Our AI will check for digital tampering, metadata manipulation, image alterations, and verify security features to determine document authenticity.
                  </AlertDescription>
                </Alert>

                {/* Submit Button */}
                <Button
                  type="submit"
                  disabled={!file || analyzing}
                  className="w-full bg-brand-primary text-white hover:bg-brand-primary/90 font-semibold"
                >
                  {analyzing ? (
                    <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Running Tamper Detection…</>
                  ) : (
                    <><Scan className="mr-2 h-4 w-4" /> Verify Document</>
                  )}
                </Button>
              </form>
            </CardContent>
          </Card>
        ) : (
          /* ── Analysis Results ── */
          <div className="space-y-5">
            {/* Authenticity Score */}
            <Card className={cn("border", getAuthenticityColor(analysis.authenticityScore).border)}>
              <CardHeader className="pb-4">
                <div className="flex items-center justify-between">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <div className={cn(
                      "flex h-7 w-7 items-center justify-center rounded-lg",
                      analysis.isTampered ? "bg-red-500" : "bg-green-500"
                    )}>
                      {analysis.isTampered ? <XCircle className="h-4 w-4 text-white" /> : <CheckCircle2 className="h-4 w-4 text-white" />}
                    </div>
                    Document Authenticity
                  </CardTitle>
                  <Badge className={cn("border", getAuthenticityColor(analysis.authenticityScore).text)}>
                    {getAuthenticityColor(analysis.authenticityScore).label}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent>
                <div className="space-y-4">
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-sm text-muted-foreground">Authenticity Score</span>
                    <span className={cn("text-3xl font-bold", getAuthenticityColor(analysis.authenticityScore).text)}>
                      {analysis.authenticityScore}%
                    </span>
                  </div>
                  <Progress value={analysis.authenticityScore} className="h-3" />
                  <div className="flex items-center gap-2 pt-2">
                    <Sparkles className="h-4 w-4 text-brand-primary" />
                    <span className="text-xs text-muted-foreground">AI Confidence: {analysis.confidence}%</span>
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* Document Details */}
            <div className="grid gap-4 md:grid-cols-3">
              <Card className="border border-border bg-muted">
                <CardContent className="pt-5 pb-4">
                  <div className="flex items-center gap-2 mb-1.5">
                    <IdCard className="h-4 w-4 text-muted-foreground" />
                    <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">Document Type</p>
                  </div>
                  <p className="text-lg font-bold text-foreground">{analysis.documentType}</p>
                </CardContent>
              </Card>

              <Card className="border border-border bg-muted">
                <CardContent className="pt-5 pb-4">
                  <div className="flex items-center gap-2 mb-1.5">
                    <FileText className="h-4 w-4 text-muted-foreground" />
                    <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">Issue Date</p>
                  </div>
                  <p className="text-lg font-bold text-foreground">{analysis.issueDate}</p>
                </CardContent>
              </Card>

              <Card className="border border-border bg-muted">
                <CardContent className="pt-5 pb-4">
                  <div className="flex items-center gap-2 mb-1.5">
                    <AlertCircle className="h-4 w-4 text-muted-foreground" />
                    <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">Expiry Date</p>
                  </div>
                  <p className="text-lg font-bold text-foreground">{analysis.expiryDate}</p>
                </CardContent>
              </Card>
            </div>

            {/* Verification Findings */}
            <Card className="border border-border">
              <CardHeader className="pb-4">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Eye className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  Detailed Findings
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-2">
                  {analysis.findings.map((finding, idx) => (
                    <div
                      key={idx}
                      className={cn(
                        "flex items-start gap-3 p-3 rounded-lg border",
                        finding.type === 'pass' && "bg-green-50 border-green-200",
                        finding.type === 'warning' && "bg-amber-50 border-amber-200",
                        finding.type === 'fail' && "bg-red-50 border-red-200"
                      )}
                    >
                      <div className="shrink-0 mt-0.5">
                        {finding.type === 'pass' && <CheckCircle className="h-5 w-5 text-green-600" />}
                        {finding.type === 'warning' && <AlertTriangle className="h-5 w-5 text-amber-600" />}
                        {finding.type === 'fail' && <XCircle className="h-5 w-5 text-red-600" />}
                      </div>
                      <div className="flex-1">
                        <p className="text-sm font-semibold text-foreground">{finding.label}</p>
                        <p className="text-xs text-muted-foreground mt-0.5">{finding.description}</p>
                      </div>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            {/* Security Features */}
            <Card className="border border-border">
              <CardHeader className="pb-4">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Shield className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  Security Features Detected
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-3 gap-4">
                  {[
                    ['Watermark', analysis.securityFeatures.watermark],
                    ['Hologram', analysis.securityFeatures.hologram],
                    ['Microtext', analysis.securityFeatures.microtext],
                  ].map(([label, present]) => (
                    <div key={label} className={cn(
                      "text-center p-3 rounded-lg border",
                      present ? "bg-green-50 border-green-200" : "bg-muted border-border"
                    )}>
                      <div className="flex justify-center mb-2">
                        {present
                          ? <CheckCircle className="h-6 w-6 text-green-600" />
                          : <XCircle className="h-6 w-6 text-muted-foreground" />}
                      </div>
                      <p className="text-xs font-medium text-muted-foreground">{label}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">{present ? 'Verified' : 'Not Detected'}</p>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            {/* Action Button */}
            <Button
              onClick={handleReset}
              variant="outline"
              className="w-full"
            >
              Verify Another Document
            </Button>
          </div>
        )}
      </div>
    </div>
  );
};

export default IdentityInsight;