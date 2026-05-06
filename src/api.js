import axios from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "/api",
  timeout: 20000,
});

function toApiError(error, fallback) {
  const message = error.response?.data?.error || error.message || fallback;
  return new Error(message);
}

export async function uploadLogFile({ filename, content, sizeBytes }) {
  try {
    const response = await api.post("/v1/upload", {
      filename,
      content,
      size_bytes: sizeBytes,
    });
    return response.data;
  } catch (error) {
    throw toApiError(error, "Upload failed.");
  }
}

export async function getJob(jobId) {
  try {
    const response = await api.get(`/v1/jobs/${jobId}`);
    return response.data;
  } catch (error) {
    throw toApiError(error, "Job lookup failed.");
  }
}

export async function getJobStatus(jobId) {
  try {
    const response = await api.get(`/v1/jobs/${jobId}/status`);
    return response.data;
  } catch (error) {
    throw toApiError(error, "Job status lookup failed.");
  }
}

export async function estimateJob(jobId, payload) {
  try {
    const response = await api.post(`/v1/jobs/${jobId}/estimate`, payload);
    return response.data;
  } catch (error) {
    throw toApiError(error, "Cost estimation failed.");
  }
}

export async function generateReport(payload) {
  try {
    const response = await api.post("/v1/report", payload);
    return response.data;
  } catch (error) {
    throw toApiError(error, "Report generation failed.");
  }
}

export function buildExportUrl(jobId, { format = "csv", filter = "all" } = {}) {
  const params = new URLSearchParams({ format, filter });
  return `${api.defaults.baseURL}/v1/jobs/${jobId}/export?${params.toString()}`;
}
