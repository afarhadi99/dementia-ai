import { ShieldCheck } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";
import { Logo } from "@/components/brand/logo";
import { cn } from "@/lib/utils";

export type AuthPanel = {
  /** Small label above the panel heading. */
  label: string;
  title: string;
  /** Short reassurance lines, shown as a numbered sequence. */
  steps?: string[];
  body?: string;
  /** Show the sample garden photo with a line from the sample conversation. */
  photo?: boolean;
};

/**
 * Two-column layout for sign-up, sign-in and access-code screens.
 * Left: the form on paper. Right (desktop): a calm night panel with reassurance copy.
 * On small screens the panel follows the form as a compact band, so the form always comes first.
 */
export function AuthShell({ children, panel, headerAction }: { children: ReactNode; panel: AuthPanel; headerAction?: ReactNode }) {
  return (
    <div className="min-h-dvh bg-background lg:grid lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
      <div className="paper-grain flex min-h-dvh flex-col">
        <header className="flex items-center justify-between gap-4 px-5 pt-5 sm:px-10 sm:pt-8 lg:px-14">
          <Link href="/" className="rounded-md" aria-label="Daylily home">
            <Logo />
          </Link>
          {headerAction && <div className="flex items-center">{headerAction}</div>}
        </header>

        <main id="main" className="flex flex-1 flex-col justify-center px-5 py-10 sm:px-10 sm:py-14 lg:px-14">
          <div className="mx-auto w-full max-w-[34rem]">{children}</div>
        </main>

        <p className="flex items-center gap-2 px-5 pb-6 text-base text-muted-foreground sm:px-10 lg:px-14">
          <ShieldCheck className="size-5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
          Prototype. Use sample information only.
        </p>
      </div>

      <AuthAside panel={panel} />
    </div>
  );
}

function AuthAside({ panel }: { panel: AuthPanel }) {
  return (
    <aside aria-labelledby="auth-panel-title"
      className={cn("relative overflow-hidden bg-night px-5 py-12 text-night-foreground sm:px-10 lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col lg:px-14 lg:py-14",
        panel.photo ? "lg:justify-between" : "lg:justify-center")}>
      {/* A quiet petal shape in the corner; decorative only. */}
      <svg viewBox="0 0 200 200" aria-hidden="true" className="pointer-events-none absolute -top-16 -right-16 size-72 opacity-[0.12]">
        {[0, 120, 240].map((angle) => (
          <path key={angle} transform={`rotate(${angle} 100 100)`} className="fill-bloom"
            d="M100 98 C 70 70, 68 30, 100 4 C 132 30, 130 70, 100 98 Z" />
        ))}
      </svg>

      <div className="relative max-w-md">
        <p className="text-[0.8125rem] font-bold tracking-[0.14em] text-sun uppercase">{panel.label}</p>
        <h2 id="auth-panel-title" className="font-display-soft mt-4 text-[2rem] leading-[1.08] font-medium tracking-[-0.02em] lg:text-[2.625rem]">
          {panel.title}
        </h2>
        {panel.body && <p className="mt-5 text-lg text-night-muted">{panel.body}</p>}
        {panel.steps && (
          <ol className="mt-8 grid gap-5">
            {panel.steps.map((step, index) => (
              <li key={step} className="grid grid-cols-[2.25rem_1fr] items-baseline gap-3">
                <span aria-hidden="true" className="font-display-soft text-2xl leading-none text-sun">{index + 1}</span>
                <span className="text-lg leading-snug">{step}</span>
              </li>
            ))}
          </ol>
        )}
      </div>

      {panel.photo && (
        <figure className="relative mt-12 hidden max-w-md lg:block">
          <div className="overflow-hidden rounded-[1.75rem] ring-1 ring-night-foreground/10">
            <Image src="/maya-in-the-garden.webp" width={960} height={640} sizes="(min-width: 1024px) 28rem, 0px" loading="eager"
              alt="Maya holding a bowl of tomatoes in a garden" className="aspect-[3/2] h-auto w-full object-cover" />
          </div>
          <figcaption className="mt-5 border-l-2 border-bloom pl-4">
            <span className="font-display-soft block text-xl leading-snug">“Maya is your granddaughter.”</span>
            <span className="mt-1 block text-base text-night-muted">From the sample conversation with June’s fictional profile.</span>
          </figcaption>
        </figure>
      )}
    </aside>
  );
}

/** Page heading block used at the top of each auth form. */
export function AuthHeading({ eyebrow, title, children }: { eyebrow: string; title: ReactNode; children?: ReactNode }) {
  return (
    <header className="mb-8">
      <p className="eyebrow">{eyebrow}</p>
      <h1 className="font-display-soft mt-3 text-[2.5rem] leading-[1.04] font-medium tracking-[-0.025em] sm:text-[3.25rem]">{title}</h1>
      {children && <p className="mt-4 max-w-[34rem] text-lg text-muted-foreground">{children}</p>}
    </header>
  );
}
