import Link from "next/link";

const links = [
  { href: "/signup", label: "Create a household" },
  { href: "/signin", label: "Sign in" },
  { href: "/setup?view=pair", label: "Pair this device" },
];

/** A slim note on the sample companion: whose profile this is, and where to go for a real household. */
export function DemoBanner() {
  return (
    <div className="border-b border-primary/10 bg-garden-soft">
      <div className="page-width flex flex-wrap items-center justify-between gap-x-6 gap-y-1 py-1.5">
        <p className="py-2 font-semibold text-foreground">
          You’re trying Daylily with June’s fictional profile.
        </p>
        <nav aria-label="Household access" className="-mx-2 flex flex-wrap items-center">
          {links.map((link) => (
            <Link key={link.href} href={link.href}
              className="inline-flex min-h-11 items-center rounded-md px-2 font-bold text-primary underline decoration-primary/40 underline-offset-4 transition-colors hover:decoration-primary">
              {link.label}
            </Link>
          ))}
        </nav>
      </div>
    </div>
  );
}
