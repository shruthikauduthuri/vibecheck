import axios from "axios";
import { translateLocally, EXAMPLE_PROMPTS } from "./localTranslator.js";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "/api",
  timeout: 6000,
});

export async function getExamples() {
  try {
    const response = await api.get("/examples");
    return response.data.examples || EXAMPLE_PROMPTS;
  } catch {
    return EXAMPLE_PROMPTS;
  }
}

export async function translateText(payload) {
  try {
    const response = await api.post("/translate", payload);
    return response.data;
  } catch (error) {
    if (error.response?.data?.error) {
      throw new Error(error.response.data.error);
    }
    return translateLocally(payload.text, payload.direction);
  }
}

export async function submitFeedback(payload) {
  try {
    await api.post("/feedback", payload);
  } catch {
    return { status: "queued-locally" };
  }
  return { status: "ok" };
}
