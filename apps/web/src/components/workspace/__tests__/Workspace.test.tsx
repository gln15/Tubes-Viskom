import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClientError } from "@/lib/api/client";
import { pngFile, result, screen as screenFixture } from "@/lib/__tests__/fixtures";
import { Workspace } from "../Workspace";

const groundImage = vi.fn();
const screenImage = vi.fn();
const preprocessImage = vi.fn();
vi.mock("@/lib/api/client", async (orig) => ({
  ...(await orig<typeof import("@/lib/api/client")>()),
  groundImage: (...a: unknown[]) => groundImage(...a),
  screenImage: (...a: unknown[]) => screenImage(...a),
  preprocessImage: (...a: unknown[]) => preprocessImage(...a),
}));
const update = vi.fn();
vi.mock("@/lib/supabase/client", () => ({
  createBrowserSupabase: () => ({
    from: (table: string) => ({
      update: (row: unknown) => ({
        eq: (col: string, val: unknown) => ({ select: async () => update(table, row, col, val) }),
      }),
    }),
    auth: {
      getSession: async () => ({ data: { session: { access_token: "t" } } }),
      refreshSession: async () => ({ data: { session: null } }),
    },
  }),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

beforeEach(() => {
  groundImage.mockReset();
  screenImage.mockReset();
  preprocessImage.mockReset();
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
  HTMLImageElement.prototype.decode = () => Promise.resolve();
  HTMLCanvasElement.prototype.getContext = () => null; // jsdom has no canvas
});

async function setup({ accept = true } = {}) {
  const user = userEvent.setup();
  render(<Workspace />);
  if (accept) {
    await user.click(screen.getByLabelText("Saya memahami dan menyetujui"));
    await user.click(screen.getByRole("button", { name: "Lanjutkan ke workspace" }));
  }
  return user;
}

async function fillAndAnalyze(user: ReturnType<typeof userEvent.setup>) {
  await user.upload(document.querySelector<HTMLInputElement>('input[type="file"]')!, pngFile());
  await user.click(screen.getByRole("button", { name: "Efusi Pleura" }));
  await user.click(screen.getByRole("button", { name: "Analisis" }));
}

describe("Workspace", () => {
  it("keeps analysis disabled until the disclaimer is accepted", async () => {
    const user = await setup({ accept: false });
    await user.upload(document.querySelector<HTMLInputElement>('input[type="file"]')!, pngFile());
    expect(screen.getByRole("button", { name: "Analisis", hidden: true })).toBeDisabled();
    await user.click(screen.getByLabelText("Saya memahami dan menyetujui"));
    await user.click(screen.getByRole("button", { name: "Lanjutkan ke workspace" }));
    await user.click(screen.getByRole("button", { name: "Efusi Pleura" }));
    expect(screen.getByRole("button", { name: "Analisis" })).toBeEnabled();
  });

  it("fills the prompt from a chip", async () => {
    const user = await setup();
    await user.click(screen.getByRole("button", { name: "Kardiomegali" }));
    expect(screen.getByRole("textbox")).toHaveValue("Lokalisasi pembesaran jantung");
    expect(screen.getByRole("button", { name: "Kardiomegali" })).toHaveAttribute("aria-pressed", "true");
  });

  it("rejects a non-image file on the client", async () => {
    const user = userEvent.setup({ applyAccept: false });
    render(<Workspace />);
    await user.upload(document.querySelector<HTMLInputElement>('input[type="file"]')!, pngFile("a.gif", "image/gif"));
    expect(screen.getByText(/Format tidak didukung/)).toBeInTheDocument();
  });

  it("shows the finding, confidence and translation on success", async () => {
    groundImage.mockResolvedValue(result());
    const user = await setup();
    await fillAndAnalyze(user);
    expect(await screen.findByText("Efusi pleura")).toBeInTheDocument();
    expect(screen.getByText("Lokasi: lapang paru kanan zona bawah")).toBeInTheDocument();
    expect(screen.getAllByText("80,0%").length).toBeGreaterThan(0);
    expect(screen.getByText(/pleural effusion/, { selector: "span" })).toBeInTheDocument();
    expect(groundImage.mock.calls[0][0]).toMatchObject({ prompt: "Deteksi area efusi pleura" });
  });

  it("shows not-found when below threshold, and the slider changes it locally", async () => {
    groundImage.mockResolvedValue(result({ finding_detected: false, confidence_score: 0.2, threshold_used: 0.5 }));
    const user = await setup();
    await fillAndAnalyze(user);
    expect(await screen.findByText("Tidak ditemukan temuan signifikan")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Ambang keyakinan/), { target: { value: "0.15" } }); // jsdom ignores arrow keys on range
    expect(screen.getByText("Efusi pleura")).toBeInTheDocument();
    expect((screen.getByLabelText("Analisis") as HTMLTextAreaElement).value).toContain("Efusi pleura terlokalisasi");
    expect(groundImage).toHaveBeenCalledTimes(1);
  });

  it("suggests chips for an out-of-vocabulary query", async () => {
    groundImage.mockResolvedValue(result({ warnings: ["QUERY_OUT_OF_VOCAB"] }));
    const user = await setup();
    await fillAndAnalyze(user);
    expect(await screen.findByText(/tidak memuat temuan yang dikenali/)).toBeInTheDocument();
  });

  it("shows the Indonesian message for NOT_CHEST_XRAY without a retry button", async () => {
    groundImage.mockRejectedValue(new ApiClientError("NOT_CHEST_XRAY", 422));
    const user = await setup();
    await fillAndAnalyze(user);
    expect(await screen.findByText("Gambar tampaknya bukan rontgen dada PA/AP.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Coba lagi" })).toBeNull();
  });

  it("retries after a timeout", async () => {
    groundImage.mockRejectedValueOnce(new ApiClientError("TIMEOUT", 0)).mockResolvedValueOnce(result());
    const user = await setup();
    await fillAndAnalyze(user);
    await user.click(await screen.findByRole("button", { name: "Coba lagi" }));
    expect(await screen.findByText("Efusi pleura")).toBeInTheDocument();
    expect(groundImage).toHaveBeenCalledTimes(2);
  });

  it("converts a DICOM to PNG once, previews it, and analyses the PNG", async () => {
    preprocessImage.mockResolvedValue(new Blob([new Uint8Array(8)], { type: "image/png" }));
    groundImage.mockResolvedValue(result());
    const user = await setup();
    await user.upload(document.querySelector<HTMLInputElement>('input[type="file"]')!, pngFile("scan.dicom", ""));
    expect(await screen.findByAltText("Rontgen dada yang diunggah")).toHaveAttribute("src", "blob:x");
    await user.click(screen.getByRole("button", { name: "Efusi Pleura" }));
    await user.click(screen.getByRole("button", { name: "Analisis" }));
    await screen.findByText("Efusi pleura");
    const sent = groundImage.mock.calls[0][0].file as File;
    expect([sent.name, sent.type]).toEqual(["scan.png", "image/png"]);
  });

  it("screens all classes, lists suspected findings, and selects a row", async () => {
    screenImage.mockResolvedValue(screenFixture({ 10: 0.9, 3: 0.6 }));
    const user = await setup();
    await user.upload(document.querySelector<HTMLInputElement>('input[type="file"]')!, pngFile());
    await user.click(screen.getByRole("button", { name: "Skrining semua temuan" }));
    expect(await screen.findByText("2 temuan curiga")).toBeInTheDocument();
    const row = screen.getByRole("button", { name: /Efusi pleura/ });
    await user.click(row);
    expect(row).toHaveAttribute("aria-pressed", "true");
    expect((screen.getByLabelText("Analisis") as HTMLTextAreaElement).value).toContain("Temuan curiga (2):");
    // One threshold drives the list too.
    fireEvent.change(screen.getByLabelText(/Ambang keyakinan/), { target: { value: "0.95" } });
    expect(screen.getByText("Tidak ada temuan di atas ambang")).toBeInTheDocument();
    expect(groundImage).not.toHaveBeenCalled();
  });

  it("keeps the doctor's edit of the analysis until 'Buat ulang'", async () => {
    groundImage.mockResolvedValue(result());
    const user = await setup();
    await fillAndAnalyze(user);
    const box = await screen.findByLabelText("Analisis");
    await user.clear(box);
    await user.type(box, "Catatan dokter");
    expect(box).toHaveValue("Catatan dokter");
    await user.click(screen.getByRole("button", { name: /Buat ulang/ }));
    expect((box as HTMLTextAreaElement).value).toContain("Efusi pleura");
  });

  it("'Analisis Baru' clears the image, prompt and result", async () => {
    groundImage.mockResolvedValue(result());
    const user = await setup();
    await fillAndAnalyze(user);
    await user.click(await screen.findByRole("button", { name: /Analisis Baru/ }));
    await waitFor(() => expect(screen.getByRole("textbox")).toHaveValue(""));
    expect(screen.queryByText("Efusi pleura")).toBeNull();
    expect(screen.getByText("Belum ada citra. Unggah CXR di langkah 1.")).toBeInTheDocument();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:x");
  });

  it("saves the analysis text into the stored history record", async () => {
    groundImage.mockResolvedValue(result({ record_id: "rec-1", retention_policy: "stored" }));
    update.mockResolvedValue({ data: [{ record_id: "rec-1" }], error: null });
    const user = await setup();
    await fillAndAnalyze(user);
    await user.click(await screen.findByRole("button", { name: /Simpan ke riwayat/ }));
    expect(await screen.findByText("Tersimpan")).toBeInTheDocument();
    const [table, row, col, val] = update.mock.calls[0];
    expect([table, col, val]).toEqual(["analysis_records", "record_id", "rec-1"]);
    expect((row as { notes: string }).notes).toContain("Efusi pleura terlokalisasi");
  });

  it("has no save button when the result was not stored", async () => {
    groundImage.mockResolvedValue(result());
    const user = await setup();
    await fillAndAnalyze(user);
    await screen.findByText("Efusi pleura");
    expect(screen.queryByRole("button", { name: /Simpan ke riwayat/ })).toBeNull();
  });
});
