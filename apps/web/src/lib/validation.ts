import { MAX_DICOM_BYTES, MAX_UPLOAD_BYTES, PROMPT_MAX, PROMPT_MIN } from "./constants";

const IMAGE_TYPES: Record<string, readonly string[]> = {
  "image/png": [".png"],
  "image/jpeg": [".jpg", ".jpeg"],
};
const DICOM_EXTS = new Set([".dcm", ".dicom"]);
const DICOM_TYPES = new Set(["", "application/dicom", "application/octet-stream"]);

export function isDicomFile(file: File): boolean {
  const dot = file.name.lastIndexOf(".");
  return dot >= 0 && DICOM_EXTS.has(file.name.slice(dot).toLowerCase()) && DICOM_TYPES.has(file.type);
}

/** Client-side check only; the API re-checks magic bytes. Returns an error message or null. */
export function validateImageFile(file: File): string | null {
  if (file.size === 0) return "File kosong.";
  if (isDicomFile(file)) return file.size > MAX_DICOM_BYTES ? "Ukuran file DICOM melebihi 25 MB." : null;
  const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
  if (!IMAGE_TYPES[file.type]?.includes(ext)) return "Format tidak didukung. Gunakan file JPG, PNG, atau DICOM.";
  if (file.size > MAX_UPLOAD_BYTES) return "Ukuran file melebihi 10 MB.";
  return null;
}

export function validatePrompt(text: string): string | null {
  const n = [...text.trim()].length; // count characters, not UTF-16 units, like the API
  if (n < PROMPT_MIN || n > PROMPT_MAX) return `Kueri harus ${PROMPT_MIN}–${PROMPT_MAX} karakter.`;
  return null;
}

export const normalizeStr = (s: string) => s.replace(/[\s-]/g, "");

export type RegisterInput = {
  fullName: string;
  email: string;
  password: string;
  strNumber: string;
  sipNumber: string;
  hospitalClinic: string;
};

export type RegisterErrors = Partial<Record<keyof RegisterInput, string>>;

export function validateRegisterForm(
  input: RegisterInput,
): { ok: true; data: RegisterInput } | { ok: false; errors: RegisterErrors } {
  const data = {
    fullName: input.fullName.trim(),
    email: input.email.trim(),
    password: input.password,
    strNumber: normalizeStr(input.strNumber),
    sipNumber: input.sipNumber.trim(),
    hospitalClinic: input.hospitalClinic.trim(),
  };
  const errors: RegisterErrors = {};
  if (!data.fullName) errors.fullName = "Nama lengkap wajib diisi.";
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(data.email)) errors.email = "Email tidak valid.";
  if (data.password.length < 8) errors.password = "Password minimal 8 karakter.";
  if (!/^[0-9]{16}$/.test(data.strNumber)) errors.strNumber = "No. STR harus 16 digit angka.";
  if (!data.sipNumber) errors.sipNumber = "No. SIP wajib diisi.";
  if (!data.hospitalClinic) errors.hospitalClinic = "RS/klinik wajib diisi.";
  return Object.keys(errors).length ? { ok: false, errors } : { ok: true, data };
}

export type StrStatus = "invalid_format" | "not_found" | "inactive" | "expired" | "taken";

// Codes returned by public.check_str (supabase/migrations).
export const STR_ERROR_MESSAGES: Record<StrStatus, string> = {
  invalid_format: "No. STR harus 16 digit angka.",
  not_found: "No. STR tidak ditemukan di registri.",
  inactive: "STR tidak aktif.",
  expired: "STR sudah tidak berlaku.",
  taken: "No. STR sudah dipakai akun lain.",
};
