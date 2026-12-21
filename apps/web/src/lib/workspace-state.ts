import type { ApiErrorCode, GroundResult, ScreenResult } from "./api/client";
import { validatePrompt } from "./validation";

export type Phase = "idle" | "preparing" | "submitting" | "success" | "error";

export type WorkspaceState = {
  disclaimerAccepted: boolean;
  file: File | null;
  previewUrl: string | null;
  prompt: string;
  phase: Phase;
  requestSeq: number;
  /** Only one of result (free query) and screen (all classes) is set: the latest analysis. */
  result: GroundResult | null;
  screen: ScreenResult | null;
  error: { code: ApiErrorCode; message: string } | null;
  threshold: number;
  showAttention: boolean;
  selected: number | null; // index into the findings list
  analysisEdit: string | null; // the doctor's edit of the generated analysis
};

export type WorkspaceAction =
  | { type: "acceptDisclaimer" }
  | { type: "setFile"; file: File; previewUrl: string | null; preparing?: boolean }
  | { type: "prepared"; seq: number; file: File; previewUrl: string }
  | { type: "setPrompt"; prompt: string }
  | { type: "submit"; kind?: "ground" | "screen" }
  | { type: "success"; seq: number; result: GroundResult }
  | { type: "screened"; seq: number; screen: ScreenResult }
  | { type: "failure"; seq: number; error: { code: ApiErrorCode; message: string } }
  | { type: "setThreshold"; value: number }
  | { type: "toggleAttention" }
  | { type: "select"; index: number | null }
  | { type: "setAnalysis"; text: string | null }
  | { type: "reset" };

export const initialState: WorkspaceState = {
  disclaimerAccepted: false,
  file: null,
  previewUrl: null,
  prompt: "",
  phase: "idle",
  requestSeq: 0,
  result: null,
  screen: null,
  error: null,
  threshold: 0.5,
  showAttention: false,
  selected: null,
  analysisEdit: null,
};

const busy = (s: WorkspaceState) => s.phase === "submitting" || s.phase === "preparing";

export function canScreen(s: WorkspaceState): boolean {
  return s.disclaimerAccepted && s.file !== null && !busy(s);
}

export function canSubmit(s: WorkspaceState): boolean {
  return canScreen(s) && validatePrompt(s.prompt) === null;
}

const freshResult = { error: null, phase: "success" as const, showAttention: false, selected: null, analysisEdit: null };

export function workspaceReducer(s: WorkspaceState, a: WorkspaceAction): WorkspaceState {
  switch (a.type) {
    case "acceptDisclaimer":
      return { ...s, disclaimerAccepted: true };
    case "setFile": // a new image invalidates the previous result
      return {
        ...s,
        file: a.file,
        previewUrl: a.previewUrl,
        result: null,
        screen: null,
        error: null,
        selected: null,
        analysisEdit: null,
        phase: a.preparing ? "preparing" : "idle",
        requestSeq: s.requestSeq + 1,
      };
    case "prepared": // the DICOM was converted to PNG on the server: analyse the PNG from now on
      if (a.seq !== s.requestSeq) return s;
      return { ...s, file: a.file, previewUrl: a.previewUrl, phase: "idle" };
    case "setPrompt":
      return { ...s, prompt: a.prompt };
    case "submit": {
      const ok = a.kind === "screen" ? canScreen(s) : canSubmit(s);
      return ok ? { ...s, phase: "submitting", error: null, requestSeq: s.requestSeq + 1 } : s;
    }
    case "success":
      if (a.seq !== s.requestSeq) return s; // late response for an old or reset request
      return {
        ...s,
        ...freshResult,
        result: a.result,
        screen: null,
        previewUrl: a.result.preview_image_base64
          ? `data:image/jpeg;base64,${a.result.preview_image_base64}`
          : s.previewUrl,
        threshold: a.result.threshold_used,
      };
    case "screened":
      if (a.seq !== s.requestSeq) return s;
      return { ...s, ...freshResult, result: null, screen: a.screen, threshold: a.screen.threshold_used };
    case "failure":
      if (a.seq !== s.requestSeq) return s;
      return { ...s, phase: "error", error: a.error };
    case "setThreshold":
      return { ...s, threshold: a.value };
    case "toggleAttention":
      return { ...s, showAttention: !s.showAttention };
    case "select":
      return { ...s, selected: a.index === s.selected ? null : a.index };
    case "setAnalysis":
      return { ...s, analysisEdit: a.text };
    case "reset": // the caller revokes previewUrl
      return { ...initialState, disclaimerAccepted: s.disclaimerAccepted, requestSeq: s.requestSeq + 1 };
  }
}
