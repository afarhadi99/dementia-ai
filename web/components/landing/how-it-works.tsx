import { Keyboard, Mic } from "lucide-react";
import { cn } from "@/lib/utils";

const steps = [
  {
    title: "Set up the household",
    body: "Start for yourself or for someone you help. Enter the name they like to be called and their time zone, and create a sign-in. Everything else can wait until you are ready.",
    note: "Profile sharing stays off until you turn it on.",
  },
  {
    title: "Add the people and stories that matter",
    body: "Add a grandchild, a sister, an old friend: their name, how they are related, a few details, and a captioned photo. When someone asks about family, Daylily answers from the details you have confirmed.",
    note: "While Daylily is a prototype, please use sample people and photos.",
  },
  {
    title: "Talk, by voice or by typing",
    body: "Pair a tablet in the living room with a pairing code from your phone. The person presses Talk and asks whatever is on their mind. Replies are spoken and written out, and they can pause the voice or end the conversation whenever they like.",
    note: "Prefer typing? The same companion answers in writing.",
  },
];

export function HowItWorks() {
  return (
    <section id="how-it-works" aria-labelledby="how-title" className="border-t border-border bg-paper-deep/55 py-20 md:py-28">
      <div className="page-width grid gap-12 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-20">
        <div className="lg:sticky lg:top-28 lg:self-start">
          <p className="eyebrow">How it works</p>
          <h2 id="how-title" className="mt-4 text-[clamp(2.25rem,5vw,3.25rem)] font-medium leading-[1.06]">
            From a first name to a first conversation.
          </h2>
          <p className="mt-5 max-w-md text-lg text-muted-foreground">
            Setting up takes one sitting. Most families start with a single person and a single story, then add more over time.
          </p>
        </div>

        <ol className="grid gap-6 md:gap-8">
          {steps.map((step, index) => (
            <li key={step.title}
              className={cn(
                "relative grid gap-4 rounded-3xl border border-border bg-card p-6 sm:grid-cols-[auto_1fr] sm:gap-6 sm:p-8",
                index === 1 && "lg:ml-12",
                index === 2 && "lg:ml-24",
              )}>
              <span aria-hidden="true"
                className="font-display-soft flex size-14 items-center justify-center rounded-full bg-bloom-soft text-[1.75rem] font-medium text-bloom-ink">
                {index + 1}
              </span>
              <div>
                <h3 className="text-[1.625rem] font-medium leading-tight">
                  <span className="sr-only">Step {index + 1}: </span>{step.title}
                </h3>
                <p className="mt-3 max-w-[60ch] text-foreground/85">{step.body}</p>
                {index === 2 && (
                  <div aria-hidden="true" className="mt-5 flex flex-wrap items-center gap-3">
                    <span className="inline-flex h-14 items-center gap-2.5 rounded-full bg-primary px-7 text-lg font-bold text-primary-foreground shadow-[0_12px_24px_-14px_rgb(36_65_47/0.9)]">
                      <Mic className="size-5" strokeWidth={1.75} /> Talk
                    </span>
                    <span className="inline-flex h-12 items-center gap-2 rounded-full border border-border bg-background px-5 font-bold text-foreground/80">
                      <Keyboard className="size-5" strokeWidth={1.75} /> Type
                    </span>
                  </div>
                )}
                <p className="mt-4 border-t border-dashed border-border pt-3 text-[0.975rem] italic text-muted-foreground">{step.note}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
