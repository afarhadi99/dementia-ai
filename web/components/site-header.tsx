"use client";

import { Menu } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { Logo } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

export const marketingLinks = [
  { href: "/#how-it-works", label: "How it works" },
  { href: "/#families", label: "For families" },
  { href: "/#privacy", label: "Privacy" },
  { href: "/demo", label: "Try the demo" },
];

/**
 * Site header shared by every page.
 * - Without `actions`, it shows the marketing navigation plus Sign in / Get started.
 * - Pass `actions` (and optionally `nav={false}`) for signed-in areas, which supply their own controls.
 */
export function SiteHeader({ actions, nav = true, className }: { actions?: ReactNode; nav?: boolean; className?: string }) {
  return (
    <header className={cn("sticky top-0 z-40 border-b border-border/80 bg-background/95 backdrop-blur-sm", className)}>
      <div className="page-width flex min-h-18 items-center justify-between gap-4 py-3">
        <Link href="/" className="inline-flex min-h-12 items-center rounded-md" aria-label="Daylily home">
          <Logo />
        </Link>

        {nav && (
          <nav aria-label="Main" className="hidden items-center gap-1 lg:flex">
            {marketingLinks.map((link) => (
              <Link key={link.href} href={link.href}
                className="rounded-md px-3 py-2 text-[0.975rem] font-semibold text-foreground/80 transition-colors hover:bg-muted hover:text-foreground">
                {link.label}
              </Link>
            ))}
          </nav>
        )}

        <div className="flex items-center gap-2">
          {actions ?? (
            <>
              <Button asChild variant="ghost" className="hidden h-11 px-4 text-base sm:inline-flex">
                <Link href="/signin">Sign in</Link>
              </Button>
              <Button asChild className="h-11 rounded-full px-5 text-base">
                <Link href="/signup">Get started</Link>
              </Button>
            </>
          )}
          {nav && (
            <Sheet>
              <SheetTrigger asChild>
                <Button variant="outline" size="icon" className="size-11 lg:hidden" aria-label="Open menu">
                  <Menu aria-hidden="true" />
                </Button>
              </SheetTrigger>
              <SheetContent side="right" className="w-[min(22rem,90vw)] bg-background">
                <SheetHeader>
                  <SheetTitle><Logo /></SheetTitle>
                  <SheetDescription className="sr-only">Site navigation</SheetDescription>
                </SheetHeader>
                <nav aria-label="Mobile" className="grid gap-1 px-4">
                  {[...marketingLinks, { href: "/signin", label: "Sign in" }].map((link) => (
                    <SheetClose asChild key={link.href}>
                      <Link href={link.href} className="rounded-lg px-3 py-3 text-lg font-semibold hover:bg-muted">{link.label}</Link>
                    </SheetClose>
                  ))}
                </nav>
                <div className="mt-auto p-4">
                  <SheetClose asChild>
                    <Button asChild className="h-12 w-full rounded-full text-base"><Link href="/signup">Get started</Link></Button>
                  </SheetClose>
                </div>
              </SheetContent>
            </Sheet>
          )}
        </div>
      </div>
    </header>
  );
}
