import { describe, expect, it, vi } from "vitest";
import { ApiClientError, groundImage } from "../api/client";
import { CHIPS, DISCLAIMER_TEXT } from "../constants";
import { buildAnalysis, describeLocation, fromGround, fromScreen } from "../analysis";
import { bboxToCanvas, exportFileName, exportScale, focusIndex, formatPct, isFindingShown, jet } from "../overlay";
import { STR_ERROR_MESSAGES, validateImageFile, validatePrompt, validateRegisterForm } from "../validation";
import { canSubmit, initialState, workspaceReducer as r } from "../workspace-state";
import { pngFile, result, screen } from "./fixtures";

describe("constants", () => {
  it("has the 8 PRD chips in order and the verbatim disclaimer", () => {
    expect(CHIPS).toHaveLength(8);
    expect(CHIPS[0]).toEqual({ label: "Efusi Pleura", prompt: "Deteksi area efusi pleura" });
    expect(CHIPS[7].label).toBe("Pembesaran Aorta");
    expect(CHIPS.some((c) => c.label.includes("Edema"))).toBe(false);
    expect(DISCLAIMER_TEXT.startsWith("ThoraxGround adalah sistem bantu keputusan klinis")).toBe(true);
    expect(DISCLAIMER_TEXT).toContain("BUKAN diagnosis klinis resmi");
  });
});

describe("validation", () => {
  it("checks MIME and extension together, and the size limit", () => {
    expect(validateImageFile(pngFile())).toBeNull();
    expect(validateImageFile(pngFile("a.jpeg", "image/jpeg"))).toBeNull();
    expect(validateImageFile(pngFile("a.dcm", ""))).toBeNull();
    expect(validateImageFile(pngFile("a.dicom", "application/dicom", 20 * 1024 * 1024))).toBeNull();
    expect(validateImageFile(pngFile("a.dicom", "application/dicom", 25 * 1024 * 1024 + 1))).not.toBeNull();
    expect(validateImageFile(pngFile("a.gif", "image/gif"))).not.toBeNull();
    expect(validateImageFile(pngFile("a.png", "text/plain"))).not.toBeNull();
    expect(validateImageFile(pngFile("a.png", "image/png", 10 * 1024 * 1024 + 1))).not.toBeNull();
  });

  it("counts prompt characters after trimming", () => {
    expect(validatePrompt("  ab  ")).not.toBeNull();
    expect(validatePrompt("x".repeat(200))).toBeNull();
    expect(validatePrompt("🫁".repeat(200))).toBeNull(); // 200 characters, 400 UTF-16 units
    expect(validatePrompt("x".repeat(201))).not.toBeNull();
  });

  const reg = {
    fullName: "A",
    email: "a@b.co",
    password: "12345678",
    strNumber: "9999-0000 0000-0001",
    sipNumber: "S",
    hospitalClinic: "RS",
  };
  it("normalizes STR and validates every field", () => {
    expect(validateRegisterForm(reg)).toEqual({ ok: true, data: { ...reg, strNumber: "9999000000000001" } });
    const bad = validateRegisterForm({ ...reg, password: "short", strNumber: "123456789012345", sipNumber: " " });
    expect(bad.ok).toBe(false);
    if (!bad.ok) expect(Object.keys(bad.errors).sort()).toEqual(["password", "sipNumber", "strNumber"]);
  });

  it("has a message for every check_str failure code", () => {
    expect(Object.keys(STR_ERROR_MESSAGES).sort()).toEqual(["expired", "inactive", "invalid_format", "not_found", "taken"]);
  });
});

describe("api client", () => {
  const args = (over = {}) => ({
    file: pngFile(),
    prompt: " efusi pleura ",
    getToken: async () => "t1",
    refreshToken: async () => "t2",
    signal: new AbortController().signal,
    baseUrl: "http://api",
    ...over,
  });
  const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

  it("sends multipart with the Bearer token and trimmed prompt", async () => {
    const fetchMock = vi.fn(async () => json(200, result()));
    vi.stubGlobal("fetch", fetchMock);
    await groundImage(args());
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://api/api/v1/ground");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer t1");
    expect((init.body as FormData).get("prompt")).toBe("efusi pleura");
  });

  it("maps the error body to its code", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(415, { error_code: "UNSUPPORTED_MEDIA", request_id: "x" })));
    await expect(groundImage(args())).rejects.toMatchObject({ code: "UNSUPPORTED_MEDIA", requestId: "x" });
  });

  it("retries once after a 401 with a refreshed token", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(json(401, { error_code: "UNAUTHORIZED" })).mockResolvedValueOnce(json(200, result()));
    vi.stubGlobal("fetch", fetchMock);
    await expect(groundImage(args())).resolves.toMatchObject({ status: "success" });
    expect((fetchMock.mock.calls[1][1].headers as Record<string, string>).Authorization).toBe("Bearer t2");
  });

  it("throws UNAUTHORIZED after a second 401", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(401, { error_code: "UNAUTHORIZED" })));
    await expect(groundImage(args())).rejects.toMatchObject({ code: "UNAUTHORIZED" });
  });

  it("distinguishes abort, timeout and network failures", async () => {
    // Like real fetch: rejects at once on an already-aborted signal, otherwise when it aborts.
    const hang = (_u: string, init: RequestInit) =>
      new Promise<Response>((_, rej) => {
        const fail = () => rej(new DOMException("x", "AbortError"));
        if (init.signal?.aborted) fail();
        init.signal?.addEventListener("abort", fail);
      });
    vi.stubGlobal("fetch", vi.fn(hang));
    const ctrl = new AbortController();
    const p = groundImage(args({ signal: ctrl.signal }));
    ctrl.abort();
    await expect(p).rejects.toMatchObject({ code: "ABORTED" });
    await expect(groundImage(args({ timeoutMs: 10 }))).rejects.toMatchObject({ code: "TIMEOUT" });
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("offline"))));
    await expect(groundImage(args())).rejects.toBeInstanceOf(ApiClientError);
    await expect(groundImage(args())).rejects.toMatchObject({ code: "NETWORK" });
  });
});

describe("workspace state", () => {
  const ready = () =>
    [
      { type: "acceptDisclaimer" as const },
      { type: "setFile" as const, file: pngFile(), previewUrl: "blob:1" },
      { type: "setPrompt" as const, prompt: "efusi pleura" },
    ].reduce(r, initialState);

  it("cannot submit before the disclaimer is accepted", () => {
    const s = r(r(initialState, { type: "setFile", file: pngFile(), previewUrl: "blob:1" }), { type: "setPrompt", prompt: "efusi" });
    expect(canSubmit(s)).toBe(false);
    expect(r(s, { type: "submit" }).phase).toBe("idle");
  });

  it("blocks double submit", () => {
    const s = r(ready(), { type: "submit" });
    expect(canSubmit(s)).toBe(false);
    expect(r(s, { type: "submit" }).requestSeq).toBe(s.requestSeq);
  });

  it("ignores a late response after reset, keeping the disclaimer", () => {
    const s = r(ready(), { type: "submit" });
    const cleared = r(s, { type: "reset" });
    expect(r(cleared, { type: "success", seq: s.requestSeq, result: result() })).toBe(cleared);
    expect(cleared).toMatchObject({ disclaimerAccepted: true, file: null, prompt: "", result: null });
  });

  it("takes the threshold from the result and allows retry after an error", () => {
    const s = r(ready(), { type: "submit" });
    expect(r(s, { type: "success", seq: s.requestSeq, result: result({ threshold_used: 0.3 }) }).threshold).toBe(0.3);
    const failed = r(s, { type: "failure", seq: s.requestSeq, error: { code: "TIMEOUT", message: "x" } });
    expect(failed.phase).toBe("error");
    expect(canSubmit(failed)).toBe(true);
  });
});

describe("overlay", () => {
  it("maps normalized boxes and export scale", () => {
    expect(bboxToCanvas([0.1, 0.2, 0.5, 0.6], 1000, 500)).toEqual({ x: 100, y: 100, w: 400, h: 200 });
    expect(exportScale(4000, 5000)).toBe(4096 / 5000);
    expect(exportScale(800, 600)).toBe(1);
  });

  it("applies the API's rule: threshold, 'No finding' class and prob_no_finding", () => {
    const rule = (threshold: number) => ({ threshold, nofind: 0.5 });
    expect(isFindingShown(result(), rule(0.5))).toBe(true);
    expect(isFindingShown(result(), rule(0.85))).toBe(false);
    expect(isFindingShown(result({ class_name: "No finding" }), rule(0.05))).toBe(false);
    expect(isFindingShown(result({ prob_no_finding: 0.6 }), rule(0.05))).toBe(false); // same veto as the API
  });

  it("focuses the heatmap on the selected finding, else the first shown", () => {
    const f = fromScreen(screen({ 10: 0.9, 3: 0.6 }));
    const opts = { rule: { threshold: 0.5, nofind: 0.5 }, showAttention: true, selected: null };
    expect(focusIndex(f, opts)).toBe(0);
    expect(focusIndex(f, { ...opts, selected: 5 })).toBe(5);
  });

  it("names the export file with a local timestamp", () => {
    expect(exportFileName(new Date(2026, 0, 5, 7, 8, 9))).toBe("thoraxground_result_20260105-070809.png");
  });

  it("jet goes blue to red", () => {
    expect(jet(0)).toEqual([0, 0, 128]);
    expect(jet(1)).toEqual([128, 0, 0]);
  });
});

describe("formatPct", () => {
  it("uses the Indonesian decimal comma", () => {
    expect(formatPct(0.734)).toBe("73,4%");
    expect(formatPct(0.05)).toBe("5,0%");
  });
});

describe("analysis", () => {
  const rule = { threshold: 0.5, nofind: 0.5 };

  it("sorts screening rows by confidence and labels them in Indonesian", () => {
    const f = fromScreen(screen({ 10: 0.9, 3: 0.6 }));
    expect(f.map((x) => x.label).slice(0, 2)).toEqual(["Efusi pleura", "Kardiomegali"]);
    expect(f).toHaveLength(14);
  });

  it("describes the location in patient terms", () => {
    const [effusion, cardio] = fromScreen(screen({ 10: 0.9, 3: 0.6 }));
    expect(describeLocation(effusion)).toBe("lapang paru kanan zona bawah");
    expect(describeLocation(cardio)).toBe("regio jantung/mediastinum");
    expect(describeLocation({ central: false, location: { side: "central", zone: "mid" } })).toBe("regio sentral zona tengah");
  });

  it("lists suspected and borderline findings for a screening", () => {
    const text = buildAnalysis({ kind: "screen", findings: fromScreen(screen({ 10: 0.9, 3: 0.6, 1: 0.4 })), rule });
    expect(text).toContain("Temuan curiga (2):");
    expect(text).toContain("1. Efusi pleura: lapang paru kanan zona bawah, keyakinan 90,0%.");
    expect(text).toContain("Mendekati ambang (pertimbangkan evaluasi ulang): Atelektasis (40,0%).");
    expect(text).not.toMatch(/diagnosis(?! klinis)/i);
    // Raising the threshold changes the narrative consistently with the boxes.
    expect(buildAnalysis({ kind: "screen", findings: fromScreen(screen({ 10: 0.9 })), rule: { threshold: 0.95, nofind: 0.5 } })).toContain(
      "Tidak terdeteksi temuan di atas ambang pada 14 kelas",
    );
  });

  it("explains a free query result and its not-found case", () => {
    const g = (over = {}) => buildAnalysis({ kind: "ground", findings: fromGround(result(over)), rule, prompt: "efusi", promptEn: "effusion" });
    expect(g()).toContain("Hasil: Efusi pleura terlokalisasi di lapang paru kanan zona bawah, keyakinan 80,0%.");
    expect(g({ confidence_score: 0.2 })).toContain("di bawah ambang");
    expect(g({ prob_no_finding: 0.7 })).toContain("model menilai citra tanpa temuan");
  });
});
