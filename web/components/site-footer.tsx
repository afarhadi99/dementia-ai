import Link from "next/link";
import { Logo } from "@/components/brand/logo";

const columns = [
  { title: "Product", links: [{ href: "/demo", label: "Try the demo" }, { href: "/signup", label: "Create a household" }, { href: "/signin", label: "Sign in" }] },
  { title: "Families", links: [{ href: "/setup?view=pair", label: "Pair a device" }, { href: "/setup?view=invite", label: "Join as a caregiver" }, { href: "/setup?view=recovery", label: "Recover access" }] },
  { title: "Learn", links: [{ href: "/#how-it-works", label: "How it works" }, { href: "/#privacy", label: "Privacy" }, { href: "/#faq", label: "Questions" }] },
];

export function SiteFooter() {
  return (
    <footer className="border-t border-border bg-paper-deep/60">
      <div className="page-width grid gap-10 py-14 md:grid-cols-[1.4fr_repeat(3,1fr)]">
        <div className="max-w-xs">
          <Logo />
          <p className="mt-4 text-muted-foreground">
            A patient conversation companion for people living with memory loss, and the families who love them.
          </p>
        </div>
        {columns.map((column) => (
          <nav key={column.title} aria-label={column.title}>
            <h2 className="eyebrow">{column.title}</h2>
            <ul className="mt-2 grid">
              {column.links.map((link) => (
                <li key={link.href}>
                  <Link href={link.href} className="inline-flex min-h-11 items-center font-semibold text-foreground/85 underline-offset-4 hover:text-foreground hover:underline">
                    {link.label}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </div>
      <div className="border-t border-border">
        <p className="page-width py-5 text-sm text-muted-foreground">
          © 2026 Daylily. A research prototype. Daylily is not a medical device and does not give medical advice. Please use sample information.
        </p>
      </div>
    </footer>
  );
}
