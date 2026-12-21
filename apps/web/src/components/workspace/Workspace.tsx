"use client";

import { ListChecks, Loader2, RotateCw, Send, TriangleAlert } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { buildAnalysis, fromGround, fromScreen, type Rule } from "@/lib/analysis";
import {
  ApiClientError,
  ERROR_MESSAGES,
  type GroundResult,
  groundImage,
  preprocessImage,
  type ScreenResult,
  screenImage,
} from "@/lib/api/client";
import { CHIPS, MAX_UPLOAD_BYTES, PROMPT_MAX } from "@/lib/constants";
import { downloadResultPng, renderExport } from "@/lib/overlay";
import { createBrowserSupabase } from "@/lib/supabase/client";
import { isDicomFile, validatePrompt } from "@/lib/validation";
import { canScreen, canSubmit, initialState, workspaceReducer } from "@/lib/workspace-state";
import { DisclaimerModal } from "./DisclaimerModal";
import { PrintReport } from "./PrintReport";
import { ResultDetails } from "./ResultDetails";
import { ResultPanels } from "./ResultPanels";
import { UploadDropzone } from "./UploadDropzone";

const RETRYABLE = new Set(["TIMEOUT", "NETWORK", "INFERENCE_ERROR", "RATE_LIMITED"]);

function StepTitle({ n, children }: { n: number; children: string }) {
  return (
    <h2 className="mb-3 text-sm font-semibold text-fg">
      <span className="text-muted tabular-nums">{n}.</span> {children}
    </h2>
  );
}

export function Workspace() {
  const [state, dispatch] = useReducer(workspaceReducer, initialState);
  const [promptTouched, setPromptTouched] = useState(false);
  const supabase = useMemo(() => createBrowserSupabase(), []);
  const router = useRouter();
  const abortRef = useRef<AbortController | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const urlRef = useRef<string | null>(null);

  // Drop the object URL and cancel requests when leaving; the history lives on the server only.
  useEffect(
    () => () => {
      abortRef.current?.abort();
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    },
    [],
  );

  const auth = {
    getToken: async () => (await supabase.auth.getSession()).data.session?.access_token ?? null,
    refreshToken: async () => (await supabase.auth.refreshSession()).data.session?.access_token ?? null,
  };

  const fail = (err: unknown, seq: number) => {
    const e = err instanceof ApiClientError ? err : new ApiClientError("NETWORK", 0);
    if (e.code === "ABORTED") return;
    if (e.code === "UNAUTHORIZED") {
      router.push("/login?next=/workspace");
      return;
    }
    dispatch({ type: "failure", seq, error: { code: e.code, message: ERROR_MESSAGES[e.code] } });
  };

  const setFile = async (file: File) => {
    abortRef.current?.abort();
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    const dicom = isDicomFile(file);
    urlRef.current = dicom ? null : URL.createObjectURL(file);
    const seq = state.requestSeq + 1; // the reducer's "setFile" increments it the same way
    dispatch({ type: "setFile", file, previewUrl: urlRef.current, preparing: dicom });
    if (!dicom || !state.disclaimerAccepted) return;
    // Convert the DICOM once: instant preview, and every later analysis uploads the smaller PNG.
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const png = await preprocessImage({ file, signal: ctrl.signal, ...auth });
      urlRef.current = URL.createObjectURL(png);
      const asPng = new File([png], file.name.replace(/\.(dcm|dicom)$/i, ".png"), { type: "image/png" });
      // shortcut: a PNG above the upload limit keeps the DICOM for analysis; only the preview uses the PNG.
      dispatch({ type: "prepared", seq, file: asPng.size <= MAX_UPLOAD_BYTES ? asPng : file, previewUrl: urlRef.current });
    } catch (err) {
      fail(err, seq);
    }
  };

  const reset = () => {
    abortRef.current?.abort();
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = null;
    setPromptTouched(false);
    dispatch({ type: "reset" });
  };

  const [lastKind, setLastKind] = useState<"ground" | "screen">("ground");
  const submit = async (kind: "ground" | "screen" = "ground") => {
    if (!(kind === "screen" ? canScreen(state) : canSubmit(state)) || !state.file) return;
    setLastKind(kind);
    const seq = state.requestSeq + 1; // the reducer's "submit" increments it the same way
    dispatch({ type: "submit", kind });
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const args = { file: state.file, signal: ctrl.signal, ...auth };
      if (kind === "screen") dispatch({ type: "screened", seq, screen: await screenImage(args) });
      else dispatch({ type: "success", seq, result: await groundImage({ ...args, prompt: state.prompt }) });
    } catch (err) {
      fail(err, seq);
    }
  };

  const onImage = useCallback((img: HTMLImageElement | null) => {
    imgRef.current = img;
  }, []);
  const analysed: GroundResult | ScreenResult | null = state.result ?? state.screen;
  const findings = useMemo(
    () => (state.result ? fromGround(state.result) : state.screen ? fromScreen(state.screen) : null),
    [state.result, state.screen],
  );
  const nofind = analysed?.prob_nofind_threshold_used ?? 0.5;
  const rule: Rule = useMemo(() => ({ threshold: state.threshold, nofind }), [state.threshold, nofind]);
  const overlay = useMemo(
    () => ({ rule, showAttention: state.showAttention, selected: state.selected }),
    [rule, state.showAttention, state.selected],
  );
  const generated = useMemo(() => {
    if (!findings) return "";
    return state.result
      ? buildAnalysis({ kind: "ground", findings, rule, prompt: state.result.prompt_original_id, promptEn: state.result.prompt_translated_en })
      : buildAnalysis({ kind: "screen", findings, rule });
  }, [findings, rule, state.result]);
  const analysisText = state.analysisEdit ?? generated;
  const modelInfo = analysed ? `${analysed.model_version} · ${analysed.inference_time_ms} ms` : "";
  const reportTitle = state.result
    ? `Kueri: "${state.result.prompt_original_id}"`
    : `Skrining ${findings?.length ?? 0} kelas temuan`;

  // The report image lives only while the print dialog is open.
  const [reportUrl, setReportUrl] = useState<string | null>(null);
  const printReport = () => {
    if (!imgRef.current || !findings) return;
    const url = renderExport(imgRef.current, findings, overlay, 1600).toDataURL("image/png");
    flushSync(() => setReportUrl(url));
    window.print(); // blocks until the dialog closes
    setReportUrl(null);
  };

  // The doctor's analysis text goes into the history record the API created for this result.
  const recordId = analysed?.record_id ?? null;
  const [notes, setNotes] = useState<{ recordId: string | null; saved: string | null; error: boolean }>({
    recordId: null,
    saved: null,
    error: false,
  });
  const saveNotes = async () => {
    if (!recordId) return;
    const { data, error } = await supabase
      .from("analysis_records")
      .update({ notes: analysisText })
      .eq("record_id", recordId)
      .select("record_id");
    // No row yet: the API stores the record in the background, so a click right away can miss it.
    const failed = Boolean(error) || !data?.length;
    setNotes({ recordId, saved: failed ? null : analysisText, error: failed });
  };

  const promptError = promptTouched ? validatePrompt(state.prompt) : null;
  const submitting = state.phase === "submitting";
  const preparing = state.phase === "preparing";

  return (
    <>
      {!state.disclaimerAccepted && <DisclaimerModal onAccept={() => dispatch({ type: "acceptDisclaimer" })} />}

      {reportUrl && findings && (
        <PrintReport
          imageUrl={reportUrl}
          findings={findings}
          rule={rule}
          title={reportTitle}
          analysisText={analysisText}
          modelInfo={modelInfo}
        />
      )}

      <div className="grid flex-1 gap-6 p-4 sm:p-6 lg:grid-cols-[22rem_minmax(0,1fr)] print:hidden">
        <aside className="space-y-6">
          <section>
            <StepTitle n={1}>Unggah</StepTitle>
            <UploadDropzone fileName={state.file?.name ?? null} onFile={(f) => void setFile(f)} />
          </section>

          <section>
            <StepTitle n={2}>Analisis</StepTitle>
            <button
              type="button"
              disabled={!canScreen(state)}
              onClick={() => void submit("screen")}
              className="mb-1 inline-flex h-11 w-full cursor-pointer items-center justify-center gap-2 rounded-lg bg-primary font-semibold text-on-primary transition-colors hover:bg-primary-strong disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting && lastKind === "screen" ? (
                <Loader2 aria-hidden className="size-4 animate-spin" />
              ) : (
                <ListChecks aria-hidden className="size-4" />
              )}
              Skrining semua temuan
            </button>
            <p className="mb-4 text-xs text-muted">Mencari 14 kelas temuan sekaligus. Atau tanyakan temuan tertentu:</p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setPromptTouched(true);
                void submit();
              }}
              className="space-y-3"
            >
              <label htmlFor="prompt" className="sr-only">
                Kueri temuan dalam Bahasa Indonesia
              </label>
              <textarea
                id="prompt"
                rows={3}
                maxLength={PROMPT_MAX}
                value={state.prompt}
                placeholder="Contoh: Tunjukkan area efusi pleura di paru kanan"
                aria-invalid={promptError ? true : undefined}
                aria-describedby="prompt-help"
                onChange={(e) => dispatch({ type: "setPrompt", prompt: e.target.value })}
                onBlur={() => setPromptTouched(state.prompt.length > 0)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    e.currentTarget.form?.requestSubmit();
                  }
                }}
                className="block w-full resize-none rounded-lg border border-border-strong bg-bg p-3 text-base placeholder:text-muted focus:border-primary aria-invalid:border-danger"
              />
              <p id="prompt-help" className={`text-xs ${promptError ? "text-danger" : "text-muted"}`}>
                {promptError ?? `${[...state.prompt].length}/${PROMPT_MAX} karakter · Enter untuk analisis`}
              </p>

              <div role="group" aria-label="Pilihan cepat" className="flex flex-wrap gap-2">
                {CHIPS.map((c) => (
                  <button
                    key={c.label}
                    type="button"
                    aria-pressed={state.prompt === c.prompt}
                    onClick={() => dispatch({ type: "setPrompt", prompt: c.prompt })}
                    className="min-h-9 cursor-pointer rounded-full pointer-coarse:min-h-11 border border-border-strong px-3 text-sm transition-colors hover:border-primary aria-pressed:border-primary aria-pressed:bg-primary/15 aria-pressed:text-primary"
                  >
                    {c.label}
                  </button>
                ))}
              </div>

              <button
                type="submit"
                disabled={!canSubmit(state)}
                className="inline-flex h-11 w-full cursor-pointer items-center justify-center gap-2 rounded-lg border border-primary font-semibold text-primary transition-colors hover:bg-primary/10 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {submitting && lastKind === "ground" ? (
                  <Loader2 aria-hidden className="size-4 animate-spin" />
                ) : (
                  <Send aria-hidden className="size-4" />
                )}
                Analisis
              </button>
              {!state.file && <p className="text-xs text-muted">Unggah citra terlebih dahulu.</p>}
            </form>
          </section>

          {state.error && (
            <div role="alert" className="rounded-lg border border-danger/40 bg-danger/10 p-3 text-sm text-danger">
              <p className="flex gap-2">
                <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
                {state.error.message}
              </p>
              {RETRYABLE.has(state.error.code) && (
                <button
                  type="button"
                  onClick={() => void submit(lastKind)}
                  className="mt-2 inline-flex min-h-9 cursor-pointer pointer-coarse:min-h-11 items-center gap-1.5 rounded-md border border-danger/50 px-3 font-medium hover:bg-danger/10"
                >
                  <RotateCw aria-hidden className="size-4" /> Coba lagi
                </button>
              )}
            </div>
          )}

          {findings && (
            <ResultDetails
              result={state.result}
              findings={findings}
              rule={rule}
              showAttention={state.showAttention}
              selected={state.selected}
              analysisText={analysisText}
              modelInfo={modelInfo}
              onThreshold={(value) => dispatch({ type: "setThreshold", value })}
              onToggleAttention={() => dispatch({ type: "toggleAttention" })}
              onSelect={(index) => dispatch({ type: "select", index })}
              onAnalysisChange={(text) => dispatch({ type: "setAnalysis", text })}
              onAnalysisRegenerate={() => dispatch({ type: "setAnalysis", text: null })}
              onDownload={() => imgRef.current && downloadResultPng(imgRef.current, findings, overlay)}
              onReport={printReport}
              onSaveNotes={recordId ? () => void saveNotes() : undefined}
              notesStatus={
                notes.recordId !== recordId ? "idle" : notes.error ? "error" : notes.saved === analysisText ? "saved" : "idle"
              }
              onReset={reset}
            />
          )}
        </aside>

        <ResultPanels
          hasFile={state.file !== null}
          previewUrl={state.previewUrl}
          findings={findings}
          preparing={preparing}
          submitting={submitting}
          overlay={overlay}
          onImage={onImage}
        />
      </div>
    </>
  );
}
