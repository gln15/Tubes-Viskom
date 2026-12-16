"use client";

import { useActionState } from "react";
import { Field, FormMessage, SubmitButton } from "@/components/FormControls";
import { login } from "./actions";

export function LoginForm({ next }: { next: string }) {
  const [state, action] = useActionState(login, {});
  return (
    <form action={action} className="space-y-4" noValidate>
      <input type="hidden" name="next" value={next} />
      <FormMessage message={state.message} />
      <Field label="Email" name="email" type="email" autoComplete="email" required defaultValue={state.email} />
      <Field label="Password" name="password" type="password" autoComplete="current-password" required />
      <SubmitButton pendingText="Memproses…">Masuk</SubmitButton>
    </form>
  );
}
