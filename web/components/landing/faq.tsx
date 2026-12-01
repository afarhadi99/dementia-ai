import Link from "next/link";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";

const questions = [
  {
    q: "Is Daylily a medical device?",
    a: <p>No. Daylily is a conversation companion, not a medical device, and it does not diagnose, treat or give medical advice. If someone asks about their medicine, it suggests checking with a caregiver or pharmacist.</p>,
  },
  {
    q: "What does the person need to use it?",
    a: <p>A tablet, phone or computer with a web browser. A caregiver pairs it once with a code, and after that the person just presses Talk. A microphone helps, but typing works too, and every reply is shown in writing.</p>,
  },
  {
    q: "Does it record our conversations?",
    a: <p>No. Daylily keeps the current conversation only while it is happening and does not archive recordings or full transcripts. If the person turns memory on, it saves short notes they can read, edit and delete at any time.</p>,
  },
  {
    q: "Can several family members help?",
    a: <p>Yes. The household owner can invite other caregivers to help manage people, photos and medication reminders from their own phones.</p>,
  },
  {
    q: "What happens if we turn sharing off?",
    a: <p>Paired devices stop showing the person&rsquo;s profile, family details and photos, Daylily stops using them in conversation, and reminders on the companion pause. Your information stays in the household, and you can turn sharing back on whenever you like.</p>,
  },
  {
    q: "Is it free?",
    a: <p>Daylily is a research prototype, and there is nothing to buy. Because it is still being tested, please use sample information rather than real names, details or photos. You can also <Link href="/demo">try the demo</Link> without an account.</p>,
  },
];

export function Faq() {
  return (
    <section id="faq" aria-labelledby="faq-title" className="py-20 md:py-28">
      <div className="page-width grid gap-10 lg:grid-cols-[minmax(0,4fr)_minmax(0,8fr)] lg:gap-20">
        <div>
          <p className="eyebrow">Questions</p>
          <h2 id="faq-title" className="mt-4 text-[clamp(2.25rem,5vw,3.25rem)] font-medium leading-[1.06]">
            Things families ask us.
          </h2>
          <p className="mt-5 max-w-xs text-lg text-muted-foreground">
            The quickest way to see how Daylily talks is to{" "}
            <Link href="/demo" className="font-bold text-primary underline decoration-primary/35 underline-offset-4 hover:decoration-primary">
              try the demo
            </Link>
            .
          </p>
        </div>

        <Accordion type="single" collapsible className="border-t border-border">
          {questions.map((item, index) => (
            <AccordionItem key={item.q} value={`q-${index}`} className="border-b border-border">
              <AccordionTrigger
                className="min-h-16 items-center gap-4 rounded-md py-5 font-heading text-[1.3125rem] font-medium leading-snug hover:no-underline hover:text-primary **:data-[slot=accordion-trigger-icon]:size-5 **:data-[slot=accordion-trigger-icon]:text-primary">
                {item.q}
              </AccordionTrigger>
              <AccordionContent className="max-w-[62ch] pb-6 text-[1.0625rem] leading-relaxed text-foreground/85 [&_a]:font-bold [&_a]:text-primary">
                {item.a}
              </AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </div>
    </section>
  );
}
