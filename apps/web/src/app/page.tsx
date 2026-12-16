import { redirect } from "next/navigation";

export default function Home() {
  redirect("/workspace"); // proxy.ts sends visitors without a session to /login
}
