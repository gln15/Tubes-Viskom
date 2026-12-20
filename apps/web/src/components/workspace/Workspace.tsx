"use client";

import { Loader2, RotateCw, Send, TriangleAlert } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { ApiClientError, ERROR_MESSAGES, groundImage } from "@/lib/api/client";
import { CHIPS, PROMPT_MAX } from "@/lib/constants";
import { downloadResultPng } from "@/lib/overlay";
import { createBrowserSupabase } from "@/lib/supabase/client";
import { isDicomFile, validatePrompt } from "@/lib/validation";
import { canSubmit, initialState, workspaceReducer } from "@/lib/workspace-state";
import { DisclaimerModal } from "./DisclaimerModal";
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

  // Zero-retention in the browser too: drop the object URL and cancel requests when leaving.
  useEffect(
    () => () => {
      abortRef.current?.abort();
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    },
    [],
  );

  const setFile = (file: File) => {
    abortRef.current?.abort();
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = isDicomFile(file) ? null : URL.createObjectURL(file);
    dispatch({ type: "setFile", file, previewUrl: urlRef.current });
  };

  const reset = () => {
    abortRef.current?.abort();
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = null;
    setPromptTouched(false);
    dispatch({ type: "reset" });
  };

  const submit = async () => {
    if (!canSubmit(state) || !state.file) return;
    const seq = state.requestSeq + 1; // the reducer's "submit" increments it the same way
    dispatch({ type: "submit" });
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const result = await groundImage({
        file: state.file,
        prompt: state.prompt,
        signal: ctrl.signal,
        getToken: async () => (await supabase.auth.getSession()).data.session?.access_token ?? null,
        refreshToken: async () => (await supabase.auth.refreshSession()).data.session?.access_token ?? null,
      });
      dispatch({ type: "success", seq, result });
    } catch (err) {
      const e = err instanceof ApiClientError ? err : new ApiClientError("NETWORK", 0);
      if (e.code === "ABORTED") return;
      if (e.code === "UNAUTHORIZED") {
        router.push("/login?next=/workspace");
        return;
      }
      dispatch({ type: "failure", seq, error: { code: e.code, message: ERROR_MESSAGES[e.code] } });
    }
  };

  const onImage = useCallback((img: HTMLImageElement | null) => {
    imgRef.current = img;
  }, []);
  const overlay = useMemo(
    () => ({ threshold: state.threshold, showAttention: state.showAttention }),
    [state.threshold, state.showAttention],
  );

  const promptError = promptTouched ? validatePrompt(state.prompt) : null;
  const submitting = state.phase === "submitting";

  return (
    <>
      {!state.disclaimerAccepted && <DisclaimerModal onAccept={() => dispatch({ type: "acceptDisclaimer" })} />}

      <div className="grid flex-1 gap-6 p-4 sm:p-6 lg:grid-cols-[22rem_minmax(0,1fr)]">
        <aside className="space-y-6">
          <section>
            <StepTitle n={1}>Unggah</StepTitle>
            <UploadDropzone fileName={state.file?.name ?? null} onFile={setFile} />
          </section>

          <section>
            <StepTitle n={2}>Tanya</StepTitle>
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
                className="inline-flex h-11 w-full cursor-pointer items-center justify-center gap-2 rounded-lg bg-primary font-semibold text-on-primary transition-colors hover:bg-primary-strong disabled:cursor-not-allowed disabled:opacity-50"
              >
                {submitting ? <Loader2 aria-hidden className="size-4 animate-spin" /> : <Send aria-hidden className="size-4" />}
                {submitting ? "Menganalisis…" : "Analisis"}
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
                  onClick={() => void submit()}
                  className="mt-2 inline-flex min-h-9 cursor-pointer pointer-coarse:min-h-11 items-center gap-1.5 rounded-md border border-danger/50 px-3 font-medium hover:bg-danger/10"
                >
                  <RotateCw aria-hidden className="size-4" /> Coba lagi
                </button>
              )}
            </div>
          )}

          {state.result && (
            <ResultDetails
              result={state.result}
              threshold={state.threshold}
              showAttention={state.showAttention}
              onThreshold={(value) => dispatch({ type: "setThreshold", value })}
              onToggleAttention={() => dispatch({ type: "toggleAttention" })}
              onDownload={() => imgRef.current && state.result && downloadResultPng(imgRef.current, state.result, overlay)}
              onReset={reset}
            />
          )}
        </aside>

        <ResultPanels
          hasFile={state.file !== null}
          previewUrl={state.previewUrl}
          result={state.result}
          submitting={submitting}
          overlay={overlay}
          onImage={onImage}
        />
      </div>
    </>
  );
}
