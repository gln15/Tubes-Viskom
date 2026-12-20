import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClientError } from "@/lib/api/client";
import { pngFile, result } from "@/lib/__tests__/fixtures";
import { Workspace } from "../Workspace";

const groundImage = vi.fn();
vi.mock("@/lib/api/client", async (orig) => ({
  ...(await orig<typeof import("@/lib/api/client")>()),
  groundImage: (...a: unknown[]) => groundImage(...a),
}));
vi.mock("@/lib/supabase/client", () => ({
  createBrowserSupabase: () => ({
    auth: {
      getSession: async () => ({ data: { session: { access_token: "t" } } }),
      refreshSession: async () => ({ data: { session: null } }),
    },
  }),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

beforeEach(() => {
  groundImage.mockReset();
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
    expect(await screen.findByText("Pleural effusion")).toBeInTheDocument();
    expect(screen.getAllByText("80.0%").length).toBeGreaterThan(0);
    expect(screen.getByText(/pleural effusion/, { selector: "span" })).toBeInTheDocument();
    expect(groundImage.mock.calls[0][0]).toMatchObject({ prompt: "Deteksi area efusi pleura" });
  });

  it("shows not-found when below threshold, and the slider changes it locally", async () => {
    groundImage.mockResolvedValue(result({ finding_detected: false, confidence_score: 0.2, threshold_used: 0.5 }));
    const user = await setup();
    await fillAndAnalyze(user);
    expect(await screen.findByText("Tidak ditemukan temuan signifikan")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Ambang keyakinan/), { target: { value: "0.15" } }); // jsdom ignores arrow keys on range
    expect(screen.getByText("Pleural effusion")).toBeInTheDocument();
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
    expect(await screen.findByText("Pleural effusion")).toBeInTheDocument();
    expect(groundImage).toHaveBeenCalledTimes(2);
  });

  it("accepts DICOM uploads and renders preview_image_base64 after analysis", async () => {
    groundImage.mockResolvedValue(result({ input_format: "dicom", preview_image_base64: "AAA=" }));
    const user = await setup();
    await user.upload(document.querySelector<HTMLInputElement>('input[type="file"]')!, pngFile("scan.dicom", ""));
    expect(screen.getByText(/File DICOM siap dianalisis/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Efusi Pleura" }));
    await user.click(screen.getByRole("button", { name: "Analisis" }));
    const img = await screen.findByAltText("Rontgen dada yang diunggah");
    expect(img).toHaveAttribute("src", "data:image/jpeg;base64,AAA=");
  });

  it("'Analisis Baru' clears the image, prompt and result", async () => {
    groundImage.mockResolvedValue(result());
    const user = await setup();
    await fillAndAnalyze(user);
    await user.click(await screen.findByRole("button", { name: /Analisis Baru/ }));
    await waitFor(() => expect(screen.getByRole("textbox")).toHaveValue(""));
    expect(screen.queryByText("Pleural effusion")).toBeNull();
    expect(screen.getByText("Belum ada citra. Unggah CXR di langkah 1.")).toBeInTheDocument();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:x");
  });
});
