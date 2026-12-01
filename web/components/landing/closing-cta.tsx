import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { LogoMark } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";
import { Petal } from "@/components/landing/petal";

export function ClosingCta() {
  return (
    <section aria-labelledby="closing-title" className="pb-20 md:pb-28">
      <div className="page-width">
        <div className="paper-grain relative grid gap-12 overflow-hidden rounded-[2rem] bg-garden-soft px-6 py-14 sm:px-12 md:py-20 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:items-center">
          <Petal className="absolute -bottom-12 right-[6%] h-48 rotate-[18deg] text-primary/10 md:h-64" />
          <div className="relative">
            <LogoMark className="size-12" />
            <h2 id="closing-title" className="font-display-soft mt-6 text-[clamp(2.25rem,5.5vw,3.75rem)] font-medium leading-[1.05] tracking-[-0.03em]">
              Start with one name and one story.
            </h2>
            <p className="mt-5 max-w-xl text-lg text-foreground/85">
              Set up a household in a few minutes, or listen to Daylily talk with June, our sample profile, first. No account
              is needed for the demo.
            </p>
            <div className="mt-9 flex flex-col gap-3 sm:flex-row">
              <Button asChild className="h-12 rounded-full px-7 text-[1.0625rem] font-bold">
                <Link href="/signup">Get started <ArrowRight data-icon="inline-end" aria-hidden="true" strokeWidth={1.75} /></Link>
              </Button>
              <Button asChild variant="outline" className="h-12 rounded-full border-foreground/25 bg-transparent px-7 text-[1.0625rem] font-bold hover:bg-card">
                <Link href="/demo">Try the demo</Link>
              </Button>
            </div>
          </div>

          <figure className="relative mx-auto w-full max-w-sm rotate-[1.5deg] rounded-2xl border border-border bg-card p-6 shadow-[0_24px_50px_-28px_rgb(23_35_28/0.5)] lg:mr-0">
            <figcaption className="border-b border-dashed border-border pb-3 text-sm font-bold text-muted-foreground">
              The first thing June hears in the demo
            </figcaption>
            <blockquote className="mt-4 font-heading text-[1.5rem] leading-snug text-ink">
              &ldquo;Hello, June. I&rsquo;m Daylily, your AI companion. Would you like to talk about Maya?&rdquo;
            </blockquote>
          </figure>
        </div>
      </div>
    </section>
  );
}
