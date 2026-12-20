import type { Metadata, Viewport } from "next";
import { Figtree, Noto_Sans } from "next/font/google";
import "./globals.css";

const figtree = Figtree({ variable: "--font-figtree", subsets: ["latin"] });
const noto = Noto_Sans({ variable: "--font-noto", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "ThoraxGround",
  description: "Visual grounding rontgen dada dengan kueri Bahasa Indonesia. Prototipe akademik.",
};

export const viewport: Viewport = { themeColor: "#ffffff" };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="id" className={`${figtree.variable} ${noto.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">{children}</body>
    </html>
  );
}
