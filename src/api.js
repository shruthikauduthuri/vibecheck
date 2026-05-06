import axios from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "/api",
  timeout: 20000,
});

function toApiError(error, fallback) {
  const message = error.response?.data?.error || error.message || fallback;
  return new Error(message);
}

export async function uploadLogFile({ filename, content, contentBase64, sizeBytes }) {
  try {
    const payload = {
      filename,
      size_bytes: sizeBytes,
    };
    if (contentBase64) {
      payload.content_base64 = contentBase64;
    } else {
      payload.content = content;
    }
    const response = await api.post("/v1/upload", payload);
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
