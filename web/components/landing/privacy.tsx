import { FlaskConical } from "lucide-react";

const commitments = [
  {
    title: "Sharing is opt-in, and you can pause it",
    body: "The person's profile reaches paired devices only after someone turns sharing on. Turning it off pauses the companion's use of family details and pauses reminders on the companion.",
  },
  {
    title: "Caregivers choose what is shared",
    body: "Only the people, relationships, details and photos you add and approve reach the companion. Daylily does not go looking for anything else about your family.",
  },
  {
    title: "Memory notes are visible, editable and deletable",
    body: "Personal memory is off by default. With memory on, Daylily can use MongoDB Atlas to find saved notes by meaning. The person can read, correct or remove notes, and can pause saving and recall at any time.",
  },
  {
    title: "No recordings, no archived transcripts",
    body: "Daylily keeps the current conversation only while it is happening. It does not store recordings or full chat transcripts. If your household uses phone calls, the phone provider processes the call audio, and call recording stays off.",
  },
];

export function Privacy() {
  return (
    <section id="privacy" aria-labelledby="privacy-title" className="border-t border-border bg-paper-deep/55 py-20 md:py-28">
      <div className="page-width grid gap-12 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-20">
        <div>
          <p className="eyebrow">Privacy and trust</p>
          <h2 id="privacy-title" className="mt-4 text-[clamp(2.25rem,5vw,3.25rem)] font-medium leading-[1.06]">
            Private by default. Honest about the rest.
          </h2>
          <p className="mt-5 max-w-md text-lg text-muted-foreground">
            A family&rsquo;s stories are not data to mine. Here is plainly what Daylily keeps, and what you can change at any time.
          </p>

          <aside aria-labelledby="prototype-title" className="mt-10 rounded-2xl border border-bloom/40 bg-bloom-soft/70 p-6">
            <div className="flex items-center gap-2.5 text-bloom-ink">
              <FlaskConical className="size-5" strokeWidth={1.75} aria-hidden="true" />
              <h3 id="prototype-title" className="font-sans text-sm font-bold uppercase tracking-[0.12em]">A research prototype</h3>
            </div>
            <p className="mt-3 text-foreground/90">
              Daylily is not a medical device and does not give medical advice. It is still being tested, so please use
              sample names, details and photos rather than real ones.
            </p>
          </aside>
        </div>

        <dl className="grid content-start gap-px overflow-hidden rounded-3xl border border-border bg-border">
          {commitments.map((item) => (
            <div key={item.title} className="bg-card p-6 sm:p-8">
              <dt className="flex items-start gap-3 font-heading text-[1.375rem] font-medium leading-snug">
                <span aria-hidden="true" className="mt-2.5 size-2.5 shrink-0 rounded-full bg-bloom" />
                {item.title}
              </dt>
              <dd className="mt-2 pl-[1.375rem] text-foreground/85">{item.body}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}
