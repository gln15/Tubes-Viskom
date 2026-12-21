import type { components } from "./schema";

export type GroundResult = components["schemas"]["GroundResponse"];
export type ScreenResult = components["schemas"]["ScreenResponse"];
export type ScreenFinding = components["schemas"]["ScreenFinding"];
export type Location = components["schemas"]["Location"];

// PRD §8.6 codes, plus client-side NETWORK / ABORTED.
export type ApiErrorCode =
  | "INVALID_PROMPT"
  | "UNAUTHORIZED"
  | "UNVERIFIED_DOCTOR"
  | "PAYLOAD_TOO_LARGE"
  | "UNSUPPORTED_MEDIA"
  | "NOT_CHEST_XRAY"
  | "UNPROCESSABLE_ENTITY"
  | "RATE_LIMITED"
  | "INFERENCE_ERROR"
  | "TIMEOUT"
  | "NETWORK"
  | "ABORTED";

export const ERROR_MESSAGES: Record<ApiErrorCode, string> = {
  INVALID_PROMPT: "Kueri harus 3–200 karakter.",
  UNAUTHORIZED: "Sesi Anda berakhir. Silakan masuk kembali.",
  UNVERIFIED_DOCTOR: "Akun Anda belum terverifikasi STR.",
  PAYLOAD_TOO_LARGE: "Ukuran file melebihi batas (10 MB JPG/PNG atau 25 MB DICOM).",
  UNSUPPORTED_MEDIA: "Format file tidak didukung atau rusak. Gunakan JPG, PNG, atau DICOM.",
  NOT_CHEST_XRAY: "Gambar tampaknya bukan rontgen dada PA/AP.",
  UNPROCESSABLE_ENTITY: "Permintaan tidak lengkap. Muat ulang halaman lalu coba lagi.",
  RATE_LIMITED: "Terlalu banyak permintaan. Tunggu sebentar lalu coba lagi.",
  INFERENCE_ERROR: "Terjadi kesalahan saat analisis. Coba lagi.",
  TIMEOUT: "Server sedang dipanaskan atau sibuk. Coba lagi sebentar lagi.",
  NETWORK: "Server analisis tidak dapat dihubungi. Periksa koneksi lalu coba lagi.",
  ABORTED: "Analisis dibatalkan.",
};

export class ApiClientError extends Error {
  constructor(
    public code: ApiErrorCode,
    public status: number,
    public requestId?: string,
  ) {
    super(ERROR_MESSAGES[code]);
  }
}

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

type RequestArgs = {
  file: File;
  getToken: () => Promise<string | null>;
  refreshToken: () => Promise<string | null>;
  signal: AbortSignal;
  timeoutMs?: number;
  baseUrl?: string;
};

async function toError(res: Response): Promise<ApiClientError> {
  if (res.status === 504) return new ApiClientError("TIMEOUT", 504);
  const body = (await res.json().catch(() => null)) as { error_code?: string; request_id?: string } | null;
  const code = body?.error_code && body.error_code in ERROR_MESSAGES ? (body.error_code as ApiErrorCode) : null;
  return new ApiClientError(code ?? "INFERENCE_ERROR", res.status, body?.request_id);
}

/** POST the image straight to the inference API (not through Next.js); retries once after a 401. */
async function postImage(path: string, args: RequestArgs, fields: Record<string, string> = {}): Promise<Response> {
  const { file, signal, timeoutMs = 60_000, baseUrl = API_BASE } = args;
  const timeout = AbortSignal.timeout(timeoutMs);
  const combined = AbortSignal.any([signal, timeout]);

  const send = async (token: string | null) => {
    const form = new FormData();
    form.append("image", file);
    for (const [k, v] of Object.entries(fields)) form.append(k, v);
    try {
      return await fetch(`${baseUrl}${path}`, {
        method: "POST",
        body: form,
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        signal: combined,
      });
    } catch {
      if (signal.aborted) throw new ApiClientError("ABORTED", 0);
      if (timeout.aborted) throw new ApiClientError("TIMEOUT", 0);
      throw new ApiClientError("NETWORK", 0);
    }
  };

  let res = await send(await args.getToken());
  if (res.status === 401) {
    const fresh = await args.refreshToken();
    if (fresh) res = await send(fresh);
  }
  if (!res.ok) throw await toError(res);
  return res;
}

export async function groundImage(args: RequestArgs & { prompt: string }): Promise<GroundResult> {
  return (await (await postImage("/api/v1/ground", args, { prompt: args.prompt.trim() })).json()) as GroundResult;
}

/** All 14 finding classes in one request. */
export async function screenImage(args: RequestArgs): Promise<ScreenResult> {
  return (await (await postImage("/api/v1/screen", args)).json()) as ScreenResult;
}

/** DICOM -> lossless 8-bit PNG, decoded on the server in memory; nothing is stored. */
export async function preprocessImage(args: RequestArgs): Promise<Blob> {
  return (await postImage("/api/v1/preprocess", args)).blob();
}

/** null when the server is unreachable; Cloud Run holds the request open during a cold start. */
export async function checkHealth(signal: AbortSignal, baseUrl = API_BASE): Promise<{ warm: boolean } | null> {
  try {
    const res = await fetch(`${baseUrl}/health`, { signal });
    return res.ok ? ((await res.json()) as { warm: boolean }) : null;
  } catch {
    return null;
  }
}
