import Image from "next/image";
import { Bell, Check, MonitorSmartphone, UserPlus, Volume2 } from "lucide-react";

export function Families() {
  return (
    <section id="families" aria-labelledby="families-title" className="py-20 md:py-28">
      <div className="page-width">
        <div className="grid gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] md:items-end">
          <div>
            <p className="eyebrow">For families</p>
            <h2 id="families-title" className="mt-4 text-[clamp(2.25rem,5vw,3.25rem)] font-medium leading-[1.06]">
              You stay in charge of what Daylily knows.
            </h2>
          </div>
          <p className="max-w-[34rem] text-lg text-muted-foreground md:justify-self-end">
            Caregivers manage everything from their own phone: who appears, what gets said, which devices can talk, and who else
            can help. Nothing reaches the companion until you have approved it.
          </p>
        </div>

        <div className="mt-12 grid gap-5 lg:grid-cols-12 lg:grid-rows-[auto_auto]">
          {/* Large panel: medication reminders. */}
          <article className="relative overflow-hidden rounded-3xl bg-garden-soft p-6 sm:p-10 lg:col-span-7 lg:row-span-2">
            <div className="flex items-center gap-2 text-primary">
              <Bell className="size-5" strokeWidth={1.75} aria-hidden="true" />
              <p className="text-sm font-bold uppercase tracking-[0.12em]">Medication reminders</p>
            </div>
            <h3 className="mt-4 max-w-md text-[clamp(1.75rem,3.6vw,2.375rem)] font-medium leading-[1.1]">
              Your exact words, at the time you choose.
            </h3>
            <p className="mt-4 max-w-[52ch] text-foreground/85">
              Write the reminder the way you would say it, approve it, and pick the daily times. At each time the companion
              shows those words and can read them aloud. The person can answer &ldquo;I heard you&rdquo; or decline, and you
              see the outcome under Today.
            </p>

            {/* A static picture of the reminder as it appears on the companion. */}
            <figure className="mt-8">
              <div aria-hidden="true"
                className="relative max-w-[30rem] rotate-[0.75deg] rounded-2xl border border-border bg-card p-5 shadow-[0_24px_48px_-28px_rgb(23_35_28/0.55)] sm:p-6">
                <div className="flex items-center justify-between gap-3">
                  <p className="font-heading text-lg font-semibold">Morning tablet · 8:00 AM</p>
                  <span className="size-2.5 rounded-full bg-bloom" />
                </div>
                <p className="mt-3 font-heading text-[1.375rem] leading-snug text-ink">
                  &ldquo;Good morning, June. It&rsquo;s time for your morning tablet, with a glass of water.&rdquo;
                </p>
                <div className="mt-5 flex flex-wrap gap-2.5">
                  <span className="inline-flex h-11 items-center gap-2 rounded-lg bg-secondary px-4 font-bold text-secondary-foreground">
                    <Check className="size-4" strokeWidth={2} /> I heard you
                  </span>
                  <span className="inline-flex h-11 items-center gap-2 rounded-lg border border-border bg-background px-4 font-bold">
                    <Volume2 className="size-4" strokeWidth={1.75} /> Read aloud
                  </span>
                </div>
              </div>
              <figcaption className="mt-5 max-w-[30rem] rounded-xl border-l-4 border-bloom bg-card/70 px-4 py-3 text-[0.975rem]">
                <strong className="font-bold">An honest limit:</strong> Daylily records whether a reminder was heard or
                declined. It never guesses whether medicine was actually taken, and it gives no medical advice.
              </figcaption>
            </figure>
          </article>

          {/* Family photos. */}
          <article className="grid gap-5 rounded-3xl border border-border bg-card p-6 sm:grid-cols-[minmax(0,1fr)_9.5rem] sm:items-center sm:p-8 lg:col-span-5">
            <div>
              <h3 className="text-[1.5rem] font-medium leading-tight">Family photos with captions</h3>
              <p className="mt-3 text-foreground/85">
                Add the people who matter, how they are related, and a captioned photo. Ask &ldquo;Who is Maya?&rdquo; and
                the answer comes from you.
              </p>
            </div>
            <div aria-hidden="true" className="mx-auto w-36 -rotate-3 rounded-sm bg-background p-2 pb-3 shadow-[0_14px_30px_-16px_rgb(23_35_28/0.5)] sm:w-full">
              <Image src="/maya-in-the-garden.webp" alt="" width={960} height={640} sizes="10rem"
                className="aspect-square w-full rounded-[2px] object-cover object-[58%_50%]" />
              <p className="mt-2 text-center font-heading text-sm italic text-muted-foreground">Maya, granddaughter</p>
            </div>
          </article>

          {/* Opt-in memory. */}
          <article className="rounded-3xl border border-border bg-bloom-soft/60 p-6 sm:p-8 lg:col-span-5">
            <h3 className="text-[1.5rem] font-medium leading-tight">Memory the person controls</h3>
            <p className="mt-3 text-foreground/85">
              Off unless the person turns it on. Say &ldquo;Remember that&rdquo; and Daylily keeps a short note. They can read,
              edit or delete every note, or say &ldquo;Forget that.&rdquo; Caregivers cannot read these notes.
            </p>
            <div aria-hidden="true" className="mt-5 flex items-center justify-between gap-3 rounded-xl border border-dashed border-bloom/50 bg-card px-4 py-3">
              <p className="font-heading text-[1.0625rem] italic">&ldquo;I love growing tomatoes.&rdquo;</p>
              <span className="shrink-0 text-sm font-bold text-bloom-ink underline underline-offset-4">Forget</span>
            </div>
          </article>

          {/* Devices and caregivers, as a quieter ledger row. */}
          <div className="grid gap-px overflow-hidden rounded-3xl border border-border bg-border sm:grid-cols-2 lg:col-span-12">
            <article className="flex gap-4 bg-background p-6 sm:p-8">
              <MonitorSmartphone className="mt-1 size-6 shrink-0 text-primary" strokeWidth={1.75} aria-hidden="true" />
              <div>
                <h3 className="text-[1.375rem] font-medium leading-tight">Paired devices</h3>
                <p className="mt-2 text-foreground/85">
                  Turn a tablet or spare phone into the person&rsquo;s companion with a pairing code. No password to remember.
                  Revoke a device in one step if it goes missing.
                </p>
              </div>
            </article>
            <article className="flex gap-4 bg-background p-6 sm:p-8">
              <UserPlus className="mt-1 size-6 shrink-0 text-primary" strokeWidth={1.75} aria-hidden="true" />
              <div>
                <h3 className="text-[1.375rem] font-medium leading-tight">Caregiver invitations</h3>
                <p className="mt-2 text-foreground/85">
                  Invite a sibling, a partner or a paid carer to help manage people, photos and reminders, so no one has to
                  do it all alone.
                </p>
              </div>
            </article>
          </div>
        </div>
      </div>
    </section>
  );
}
