import type { ApiErrorCode, GroundResult } from "./api/client";
import { validatePrompt } from "./validation";

export type Phase = "idle" | "submitting" | "success" | "error";

export type WorkspaceState = {
  disclaimerAccepted: boolean;
  file: File | null;
  previewUrl: string | null;
  prompt: string;
  phase: Phase;
  requestSeq: number;
  result: GroundResult | null;
  error: { code: ApiErrorCode; message: string } | null;
  threshold: number;
  showAttention: boolean;
};

export type WorkspaceAction =
  | { type: "acceptDisclaimer" }
  | { type: "setFile"; file: File; previewUrl: string | null }
  | { type: "setPrompt"; prompt: string }
  | { type: "submit" }
  | { type: "success"; seq: number; result: GroundResult }
  | { type: "failure"; seq: number; error: { code: ApiErrorCode; message: string } }
  | { type: "setThreshold"; value: number }
  | { type: "toggleAttention" }
  | { type: "reset" };

export const initialState: WorkspaceState = {
  disclaimerAccepted: false,
  file: null,
  previewUrl: null,
  prompt: "",
  phase: "idle",
  requestSeq: 0,
  result: null,
  error: null,
  threshold: 0.5,
  showAttention: false,
};

export function canSubmit(s: WorkspaceState): boolean {
  return s.disclaimerAccepted && s.file !== null && validatePrompt(s.prompt) === null && s.phase !== "submitting";
}

export function workspaceReducer(s: WorkspaceState, a: WorkspaceAction): WorkspaceState {
  switch (a.type) {
    case "acceptDisclaimer":
      return { ...s, disclaimerAccepted: true };
    case "setFile": // a new image invalidates the previous result
      return { ...s, file: a.file, previewUrl: a.previewUrl, result: null, error: null, phase: "idle", requestSeq: s.requestSeq + 1 };
    case "setPrompt":
      return { ...s, prompt: a.prompt };
    case "submit":
      return canSubmit(s) ? { ...s, phase: "submitting", error: null, requestSeq: s.requestSeq + 1 } : s;
    case "success":
      if (a.seq !== s.requestSeq) return s; // late response for an old or reset request
      return {
        ...s,
        phase: "success",
        result: a.result,
        previewUrl: a.result.preview_image_base64
          ? `data:image/jpeg;base64,${a.result.preview_image_base64}`
          : s.previewUrl,
        threshold: a.result.threshold_used,
        showAttention: false,
      };
    case "failure":
      if (a.seq !== s.requestSeq) return s;
      return { ...s, phase: "error", error: a.error };
    case "setThreshold":
      return { ...s, threshold: a.value };
    case "toggleAttention":
      return { ...s, showAttention: !s.showAttention };
    case "reset": // the caller revokes previewUrl
      return { ...initialState, disclaimerAccepted: s.disclaimerAccepted, requestSeq: s.requestSeq + 1 };
  }
}
