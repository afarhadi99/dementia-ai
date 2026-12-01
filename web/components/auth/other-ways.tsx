import { ArrowRight } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

export function AuthLink({ href, children }: { href: string; children: ReactNode }) {
  return <Link href={href} className="font-bold text-primary underline underline-offset-4 hover:no-underline">{children}</Link>;
}

/** Secondary routes into Daylily, listed under the form. */
export function OtherWays({ links, children }: { links: { href: string; label: string; hint: string }[]; children?: ReactNode }) {
  return (
    <nav aria-label="Other ways to access Daylily" className="mt-10 border-t border-border pt-8">
      <ul className="grid gap-2">
        {links.map((link) => (
          <li key={link.href}>
            <Link href={link.href}
              className="group flex min-h-14 items-center justify-between gap-4 rounded-2xl border border-transparent px-4 py-3 -mx-4 transition-colors hover:border-border hover:bg-card">
              <span className="grid">
                <span className="font-bold text-primary">{link.label}</span>
                <span className="text-base text-muted-foreground">{link.hint}</span>
              </span>
              <ArrowRight className="size-5 shrink-0 text-primary transition-transform group-hover:translate-x-0.5" strokeWidth={1.75} aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ul>
      {children && <div className="mt-6 grid gap-2 text-[1.0625rem]">{children}</div>}
    </nav>
  );
}
