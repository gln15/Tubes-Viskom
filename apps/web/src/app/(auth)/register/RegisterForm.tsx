"use client";

import { useActionState } from "react";
import { Field, FormMessage, SubmitButton } from "@/components/FormControls";
import { register } from "./actions";

export function RegisterForm() {
  const [state, action] = useActionState(register, {});
  const v = state.values ?? {};
  const e = state.errors ?? {};
  return (
    <form action={action} className="space-y-4" noValidate>
      <FormMessage message={state.message} />
      {state.notice && (
        <p role="status" className="rounded-lg border border-success/40 bg-success/10 px-3 py-2 text-sm text-success">
          {state.notice}
        </p>
      )}
      <Field label="Nama lengkap" name="fullName" autoComplete="name" defaultValue={v.fullName} error={e.fullName} required />
      <Field label="Email" name="email" type="email" autoComplete="email" defaultValue={v.email} error={e.email} required />
      <Field
        label="Password"
        name="password"
        type="password"
        autoComplete="new-password"
        hint="Minimal 8 karakter."
        error={e.password}
        required
      />
      <Field
        label="No. STR"
        name="strNumber"
        inputMode="numeric"
        hint="16 digit, tanpa spasi atau tanda hubung."
        defaultValue={v.strNumber}
        error={e.strNumber}
        required
      />
      <Field label="No. SIP" name="sipNumber" defaultValue={v.sipNumber} error={e.sipNumber} required />
      <Field
        label="Rumah sakit / klinik"
        name="hospitalClinic"
        autoComplete="organization"
        defaultValue={v.hospitalClinic}
        error={e.hospitalClinic}
        required
      />
      <SubmitButton pendingText="Memverifikasi STR…">Daftar</SubmitButton>
    </form>
  );
}
