import Image from "next/image";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Petal } from "@/components/landing/petal";

/** The exchange shown on the hero letter. These are replies the June demo really gives. */
const exchange = [
  { speaker: "June", text: "Who is Maya?" },
  { speaker: "Daylily", text: "Maya is your granddaughter." },
  { speaker: "June", text: "And what do I like to grow?" },
  { speaker: "Daylily", text: "You like growing tomatoes in your garden, June." },
];

export function Hero() {
  return (
    <section aria-labelledby="hero-title" className="paper-grain relative overflow-hidden">
      <div className="page-width grid items-center gap-14 pb-20 pt-12 md:pb-28 md:pt-16 lg:grid-cols-[1.08fr_1fr] lg:gap-16 lg:pt-20">
        <div className="animate-in fade-in slide-in-from-bottom-3 fill-mode-both duration-600 ease-out">
          <p className="eyebrow">A conversation companion for memory loss</p>
          <h1 id="hero-title"
            className="font-display-soft mt-5 text-[clamp(2.9rem,8.2vw,5.5rem)] font-medium leading-[1.02] tracking-[-0.035em] text-ink">
            Someone <em className="font-normal italic text-bloom-ink">patient</em> to talk&nbsp;to, every single&nbsp;day.
          </h1>
          <p className="mt-7 max-w-[34rem] text-xl leading-relaxed text-foreground/85">
            Daylily is a gentle voice for people living with memory loss. It talks about the people and stories that matter,
            and answers the same question kindly, as often as it&rsquo;s asked. Families set it up from their phones and
            decide exactly what it knows.
          </p>

          <div className="mt-9 flex flex-col gap-3 sm:flex-row sm:items-center">
            <Button asChild className="h-12 rounded-full px-7 text-[1.0625rem] font-bold">
              <Link href="/signup">Get started <ArrowRight data-icon="inline-end" aria-hidden="true" strokeWidth={1.75} /></Link>
            </Button>
            <Button asChild variant="outline" className="h-12 rounded-full border-foreground/25 bg-transparent px-7 text-[1.0625rem] font-bold">
              <Link href="/demo">Try the demo</Link>
            </Button>
          </div>
          <p className="mt-6 text-muted-foreground">
            Already have a code?{" "}
            <Link href="/setup?view=pair"
              className="inline-flex min-h-11 items-center font-bold text-primary underline decoration-primary/35 underline-offset-4 hover:decoration-primary">
              Pair a device
            </Link>
          </p>
        </div>

        <figure className="relative mx-auto w-full max-w-[34rem] lg:mr-0 lg:pb-10">
          {/* Quiet garden shapes behind the photograph. */}
          <div aria-hidden="true" className="absolute -right-6 -top-6 size-32 rounded-full bg-sun/35 sm:size-40" />
          <Petal className="absolute -left-4 top-10 h-28 -rotate-[24deg] text-bloom/25 sm:-left-8 sm:h-36" />

          <div className="relative ml-auto w-[88%] overflow-hidden rounded-t-full rounded-b-[2rem] border-[6px] border-card bg-paper-deep shadow-[0_30px_60px_-30px_rgb(23_35_28/0.45)] lg:w-[86%]">
            <Image src="/maya-in-the-garden.webp" alt="Maya, smiling in a garden, holding a bowl of freshly picked tomatoes"
              width={960} height={640} preload sizes="(min-width: 1024px) 30rem, 90vw"
              className="aspect-square h-auto w-full object-cover object-[8%_50%]" />
          </div>

          {/* The conversation, set like a page from a letter. */}
          <figcaption
            className="animate-in fade-in slide-in-from-bottom-4 fill-mode-both relative -mt-10 w-[min(94%,22rem)] -rotate-[1.25deg] rounded-2xl border border-border bg-card px-5 pb-5 pt-4 shadow-[0_24px_50px_-28px_rgb(23_35_28/0.5)] delay-200 duration-600 ease-out sm:px-6 lg:absolute lg:bottom-0 lg:left-0 lg:mt-0 lg:w-[20.5rem]">
            <p className="flex items-center justify-between gap-3 border-b border-dashed border-border pb-3 text-sm font-bold text-muted-foreground">
              <span>From the sample conversation</span>
              <span aria-hidden="true" className="font-heading text-base font-normal italic">no. 1</span>
            </p>
            <dl className="mt-3 grid gap-3">
              {exchange.map((line, index) => (
                <div key={index} className="grid grid-cols-[4.25rem_1fr] items-baseline gap-2">
                  <dt className={line.speaker === "Daylily" ? "text-sm font-bold text-bloom-ink" : "text-sm font-bold text-muted-foreground"}>
                    {line.speaker}
                  </dt>
                  <dd className={line.speaker === "Daylily"
                    ? "font-heading text-[1.1875rem] leading-snug text-ink"
                    : "text-[1.0625rem] leading-snug text-foreground/80"}>
                    &ldquo;{line.text}&rdquo;
                  </dd>
                </div>
              ))}
            </dl>
            <p className="mt-4 flex items-center gap-2.5 rounded-full bg-garden-soft px-3.5 py-2 text-sm font-bold text-primary">
              <span aria-hidden="true" className="flex h-4 items-end gap-[3px]">
                {[0, 180, 360].map((delay) => (
                  <span key={delay} className="w-[3px] animate-pulse rounded-full bg-primary"
                    style={{ height: delay === 180 ? "100%" : "60%", animationDelay: `${delay}ms`, animationDuration: "1.6s" }} />
                ))}
              </span>
              Listening&hellip; take your time
            </p>
          </figcaption>
        </figure>
      </div>
    </section>
  );
}
