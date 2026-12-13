import apiClient from "@/services/api/apiClient";

// How long to wait between poll attempts (ms)
const POLL_INTERVAL = 3000;
// Give up after this many attempts (~5 minutes)
const MAX_POLL_ATTEMPTS = 100;

const InsightsService = {

  /**
   * Submit a statement for analysis.
   * Returns immediately with a task_id — use pollFinancial() to get the result.
   */
  submitFinancial: async (file, password = "", member_id = null) => {
    const form = new FormData();
    form.append("document", file);
    if (password)  form.append("password",  password);
    if (member_id) form.append("member_id", member_id);

    // 202 Accepted — not done yet, just queued
    const res = await apiClient.post("insights/financial/", form);
    return res.data; // { task_id, status: "processing" }
  },

  /**
   * Poll until analysis is complete or failed.
   * Resolves with the full result or rejects with an error message.
   *
   * @param {string}   task_id
   * @param {function} onProgress  — optional callback called each poll with { attempt, task_id }
   */
  pollFinancial: (task_id, onProgress = null) => {
    return new Promise((resolve, reject) => {
      let attempts = 0;

      const tick = async () => {
        attempts++;

        if (attempts > MAX_POLL_ATTEMPTS) {
          reject(new Error("Analysis timed out. Please try again."));
          return;
        }

        try {
          const res = await apiClient.get(`insights/financial/poll/${task_id}/`);
          const data = res.data;

          if (onProgress) onProgress({ attempt: attempts, task_id });

          if (data.status === "complete") {
            resolve(data);
            return;
          }

          if (data.status === "error") {
            reject(new Error(data.error || "Analysis failed."));
            return;
          }

          // Still processing — wait and try again
          setTimeout(tick, POLL_INTERVAL);

        } catch (err) {
          // 422 comes back as an axios error — extract the message
          const msg = err.response?.data?.error || err.message || "Analysis failed.";
          reject(new Error(msg));
        }
      };

      tick();
    });
  },

  /**
   * Convenience: submit + poll in one call.
   * Use this as a drop-in replacement for the old analyzeFinancial().
   *
   * @param {File}     file
   * @param {string}   password
   * @param {number}   member_id
   * @param {function} onProgress  — optional, called each poll tick
   */
  analyzeFinancial: async (file, password = "", member_id = null, onProgress = null) => {
    const { task_id } = await InsightsService.submitFinancial(file, password, member_id);
    return InsightsService.pollFinancial(task_id, onProgress);
  },

  /**
   * Analyse an identity document (National ID, Passport, etc.).
   */
  analyzeIdentity: async (file, member_id = null) => {
    const form = new FormData();
    form.append("document", file);
    if (member_id) form.append("member_id", member_id);

    const res = await apiClient.post("insights/identity/", form);
    return res.data;
  },

  /**
   * Assign a completed FinancialAnalysis to a tenant Client.
   */
  assignScoreToMember: async ({ analysis_id, member_id }) => {
    const res = await apiClient.post(
      `insights/financial/${analysis_id}/assign/`,
      { member_id },
    );
    return res.data;
  },

  /**
   * Download the PDF credit report for a FinancialAnalysis, saved under the
   * borrower's name (e.g. "Jamal_Savai_Credit_Report.pdf") from the server's
   * Content-Disposition header.
   */
  generateReport: async (analysis_id) => {
    const res = await apiClient.get(
      `insights/financial/${analysis_id}/report/`,
      // Rendering with photos can exceed the default 30s client timeout.
      { responseType: "blob", timeout: 120000 },
    );
    const disposition = res.headers?.["content-disposition"] || "";
    const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    const plain   = disposition.match(/filename="?([^";]+)"?/i);
    const filename = encoded
      ? decodeURIComponent(encoded[1])
      : plain?.[1] || `Credit_Report_${analysis_id}.pdf`;

    const url = window.URL.createObjectURL(new Blob([res.data], { type: "application/pdf" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => window.URL.revokeObjectURL(url), 10000);
  },
};

export default InsightsService;