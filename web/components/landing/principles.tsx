import { PetalSpray } from "@/components/landing/petal";

const principles = [
  { title: "Patient", body: "One thought at a time, at an unhurried pace. Quiet moments are fine." },
  { title: "Never corrects, never quizzes", body: "No tests, no “don’t you remember?” If Daylily isn’t sure, it says so gently and offers something familiar to talk about." },
  { title: "The same kindness, every time", body: "The fifth time someone asks who Maya is, the answer is as warm as the first." },
  { title: "Captions for every reply", body: "Every spoken reply is also written on the screen, so nothing depends on hearing alone." },
  { title: "Large, simple controls", body: "Talk, Pause and End, with big buttons and clear words. Typing is always there too." },
];

export function Principles() {
  return (
    <section aria-labelledby="principles-title" className="relative overflow-hidden bg-night py-20 text-night-foreground md:py-28">
      <PetalSpray className="absolute -right-10 -top-6 w-56 text-bloom/15 md:w-80" />
      <div className="page-width relative grid gap-14 lg:grid-cols-[minmax(0,6fr)_minmax(0,6fr)] lg:gap-20">
        <div>
          <p className="eyebrow !text-sun">How Daylily talks</p>
          <h2 id="principles-title" className="sr-only">Conversation principles</h2>
          <blockquote className="mt-6">
            <p className="font-display-soft text-[clamp(2.25rem,5.4vw,3.75rem)] font-normal leading-[1.08] tracking-[-0.025em]">
              <span aria-hidden="true" className="mr-1 text-bloom">&ldquo;</span>Ask me again, as many times as you like.
              I&rsquo;m <em className="italic text-sun">happy</em> to tell you.<span aria-hidden="true" className="text-bloom">&rdquo;</span>
            </p>
          </blockquote>
          <p className="mt-6 max-w-md text-lg text-night-muted">
            The promise behind every conversation. These are the rules we hold Daylily to, written down so families can hold us to
            them too.
          </p>
        </div>

        <ol className="grid content-start">
          {principles.map((item, index) => (
            <li key={item.title} className="grid grid-cols-[2.75rem_1fr] gap-x-4 border-t border-night-foreground/15 py-5 last:border-b">
              <span aria-hidden="true" className="font-display-soft pt-0.5 text-2xl text-bloom">{String(index + 1).padStart(2, "0")}</span>
              <div>
                <h3 className="text-[1.375rem] font-medium leading-tight text-night-foreground">{item.title}</h3>
                <p className="mt-1.5 text-night-muted">{item.body}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
