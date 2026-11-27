import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";
import { Logo } from "./components/Logo";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  display: "swap",
});

export const metadata: Metadata = {
  title: "MedMatch — Find clinical trials that fit you",
  description: "Match your situation against recruiting clinical trials, and check your eligibility in minutes.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={inter.variable}>
      <body className="font-sans">
        <div className="flex min-h-screen flex-col">
          <header className="sticky top-0 z-20 border-b border-slate-200/70 bg-white/75 backdrop-blur-md">
            <div className="mx-auto flex w-full max-w-6xl items-center justify-between px-5 py-3">
              <Logo />
              <span className="hidden items-center gap-1.5 rounded-full bg-accent-50 px-3 py-1 text-xs font-medium text-accent-700 sm:inline-flex">
                <span className="relative flex h-1.5 w-1.5">
                  <span className="absolute inline-flex h-full w-full animate-pulse-ring rounded-full bg-accent-400" />
                  <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-accent-500" />
                </span>
                Live trial data
              </span>
            </div>
          </header>

          <main className="mx-auto w-full max-w-6xl flex-1 px-5 py-8 sm:py-10">{children}</main>

          <footer className="border-t border-slate-200/70 bg-white/50">
            <div className="mx-auto w-full max-w-6xl px-5 py-5 text-xs leading-relaxed text-slate-500">
              MedMatch helps you discover recruiting clinical trials. It is an informational tool and
              not medical advice — always confirm eligibility and next steps with the trial team or
              your physician.
            </div>
          </footer>
        </div>
      </body>
    </html>
  );
}
