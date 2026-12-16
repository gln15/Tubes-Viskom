"use server";

import { redirect } from "next/navigation";
import { createServerSupabase } from "@/lib/supabase/server";
import {
  type RegisterErrors,
  type RegisterInput,
  STR_ERROR_MESSAGES,
  type StrStatus,
  validateRegisterForm,
} from "@/lib/validation";

export type RegisterState = {
  errors?: RegisterErrors;
  message?: string;
  notice?: string;
  values?: Partial<RegisterInput>;
};

export async function register(_prev: RegisterState, formData: FormData): Promise<RegisterState> {
  const get = (k: string) => String(formData.get(k) ?? "");
  const input: RegisterInput = {
    fullName: get("fullName"),
    email: get("email"),
    password: get("password"),
    strNumber: get("strNumber"),
    sipNumber: get("sipNumber"),
    hospitalClinic: get("hospitalClinic"),
  };
  const values = { ...input, password: "" };
  const v = validateRegisterForm(input);
  if (!v.ok) return { errors: v.errors, values };

  const supabase = await createServerSupabase();
  // Specific message first; the auth.users trigger re-checks atomically (FR-AUTH-02).
  const { data: status, error } = await supabase.rpc("check_str", { p_str: v.data.strNumber });
  if (error) return { message: "Verifikasi STR gagal. Coba lagi.", values };
  if (status !== "ok") {
    return { errors: { strNumber: STR_ERROR_MESSAGES[status as StrStatus] ?? "STR tidak valid." }, values };
  }

  const { data, error: signUpError } = await supabase.auth.signUp({
    email: v.data.email,
    password: v.data.password,
    options: {
      data: {
        full_name: v.data.fullName,
        str_number: v.data.strNumber,
        sip_number: v.data.sipNumber,
        hospital_clinic: v.data.hospitalClinic,
      },
    },
  });
  if (signUpError) {
    const taken = signUpError.code === "user_already_exists" || signUpError.code === "email_exists";
    return { message: taken ? "Email sudah terdaftar." : "Verifikasi STR gagal, coba lagi.", values };
  }
  if (!data.session) return { notice: "Pendaftaran berhasil. Cek email untuk konfirmasi, lalu masuk.", values };
  redirect("/workspace");
}
