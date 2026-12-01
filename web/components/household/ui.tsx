import type { LucideIcon } from "lucide-react";
import type { ComponentProps, ReactNode, Ref } from "react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

/*
  Building blocks for the household area ("family control room").
  Everything here uses the Daylily tokens from app/globals.css through Tailwind classes.
*/

/** Comfortable, readable buttons: at least 44px tall, 16px bold text, wraps instead of overflowing. */
export const actionClass = "h-auto min-h-11 max-w-full gap-2 rounded-lg px-4 py-2 text-base font-bold leading-tight whitespace-normal has-data-[icon=inline-start]:pl-3.5 has-data-[icon=inline-end]:pr-3.5 [&_svg:not([class*='size-'])]:size-[1.125rem]";
/** Primary actions are 48px tall. */
export const primaryActionClass = cn(actionClass, "min-h-12 px-5");
/** Outline buttons sit on cards, so give them a firmer edge and a card-coloured fill. */
export const outlineActionClass = cn(actionClass, "border-input/55 bg-card hover:border-input hover:bg-muted");
/** Quiet text button for secondary or destructive actions in lists. */
export const quietActionClass = cn(actionClass, "text-primary hover:bg-garden-soft hover:text-primary");
export const dangerQuietActionClass = cn(actionClass, "text-destructive hover:bg-destructive/10 hover:text-destructive");
/** Solid destructive confirm button used in dialogs. */
export const dangerSolidClass = "bg-destructive text-primary-foreground hover:bg-destructive/90 focus-visible:ring-destructive/30";

/** Form controls: 48px tall, 17px text, card fill and an AA-visible border. */
export const inputClass = "h-12 rounded-lg border-input/70 bg-card px-3.5 text-[1.0625rem] md:text-[1.0625rem]";
export const textareaClass = "min-h-28 rounded-lg border-input/70 bg-card px-3.5 py-3 text-[1.0625rem] leading-relaxed md:text-[1.0625rem]";
export const selectClass = "h-12 w-full min-w-0 rounded-lg border border-input/70 bg-card px-3 text-[1.0625rem] text-foreground outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/40";
export const checkboxClass = "mt-0.5 size-5 shrink-0 cursor-pointer accent-primary";
export const labelClass = "text-base font-bold leading-snug";
export const helpClass = "text-[0.9375rem] leading-normal text-muted-foreground";

/** A card-like section of the control room. */
export function Panel({ className, tone = "card", ...props }: ComponentProps<"section"> & { tone?: "card" | "garden" | "paper" }) {
  return <section
    className={cn(
      "min-w-0 scroll-mt-28 rounded-3xl border p-5 [overflow-wrap:anywhere] sm:p-7",
      tone === "card" && "border-border bg-card shadow-[0_1px_0_rgb(23_35_28/0.03),0_18px_40px_-28px_rgb(23_35_28/0.35)]",
      tone === "garden" && "border-primary/15 bg-garden-soft/70",
      tone === "paper" && "border-border bg-paper-deep/50",
      className,
    )}
    {...props}
  />;
}

/** Section heading row with an optional icon, description and action area. */
export function PanelHeader({ id, icon: Icon, title, description, actions, headingRef, focusable = false, className }: {
  id: string;
  icon?: LucideIcon;
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  headingRef?: Ref<HTMLHeadingElement>;
  focusable?: boolean;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-start justify-between gap-x-6 gap-y-4", className)}>
      <div className="flex min-w-0 flex-[1_1_16rem] items-start gap-4">
        {Icon && <span className="hidden size-11 shrink-0 place-items-center rounded-2xl bg-garden-soft text-primary sm:grid">
          <Icon aria-hidden="true" strokeWidth={1.75} className="size-5" />
        </span>}
        <div className="min-w-0">
          <h2 id={id} ref={headingRef} tabIndex={focusable ? -1 : undefined}
            className="font-heading text-[1.5rem] font-semibold leading-tight sm:text-[1.75rem]">{title}</h2>
          {description && <div className="mt-1.5 max-w-[62ch] text-muted-foreground">{description}</div>}
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** Page title block used at the top of every household screen. */
export function PageIntro({ eyebrow, title, description, children, className }: {
  eyebrow?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <header className={cn("mb-8 md:mb-12", className)}>
      {eyebrow && <p className="eyebrow mb-3">{eyebrow}</p>}
      <h1 className="font-display-soft text-[clamp(2.375rem,6vw,3.75rem)] font-medium leading-[1.04] tracking-[-0.03em] [overflow-wrap:anywhere]">{title}</h1>
      {description && <p className="mt-4 max-w-[60ch] text-lg leading-relaxed text-muted-foreground md:text-xl">{description}</p>}
      {children}
    </header>
  );
}

/** Quiet empty-state note. */
export function EmptyNote({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cn("rounded-2xl border border-dashed border-input/45 bg-background/60 px-5 py-4 text-muted-foreground", className)}>{children}</p>;
}

/** Small info callout. */
export function Callout({ icon: Icon, children, className }: {
  icon?: LucideIcon;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex items-start gap-3 rounded-2xl border border-primary/15 bg-garden-soft/70 px-4 py-3.5 text-foreground", className)}>
      {Icon && <Icon aria-hidden="true" strokeWidth={1.75} className="mt-0.5 size-5 shrink-0 text-primary" />}
      <div className="min-w-0">{children}</div>
    </div>
  );
}

export type PillTone = "neutral" | "garden" | "solid" | "sun" | "bloom" | "danger" | "outline";

const pillTones: Record<PillTone, string> = {
  neutral: "bg-muted text-muted-foreground",
  garden: "bg-garden-soft text-primary",
  solid: "bg-primary text-primary-foreground",
  sun: "bg-sun/30 text-foreground",
  bloom: "bg-bloom-soft text-accent-foreground",
  danger: "bg-destructive/10 text-destructive",
  outline: "border-input/50 bg-card text-foreground",
};

/** Readable status badge: 14px bold text, wraps when needed. A dot reinforces but never replaces the words. */
export function StatusPill({ tone = "neutral", dot = true, className, children, ...props }: ComponentProps<typeof Badge> & { tone?: PillTone; dot?: boolean }) {
  return (
    <Badge variant="secondary" className={cn("h-auto min-h-7 max-w-full gap-1.5 rounded-full px-3 py-1 text-sm font-bold leading-tight whitespace-normal", pillTones[tone], className)} {...props}>
      {dot && <span aria-hidden="true" className="size-2 shrink-0 rounded-full bg-current opacity-70" />}
      {children}
    </Badge>
  );
}

/** A row inside a panel list (devices, caregivers, calls). */
export function ListRow({ className, ...props }: ComponentProps<"li">) {
  return <li className={cn("flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-border py-4 first:border-t-0 first:pt-0 last:pb-0", className)} {...props} />;
}

/** Decorative switch that mirrors a saved on/off setting. The words next to it carry the meaning. */
export function SwitchGlyph({ on, size = "md", className }: { on: boolean; size?: "md" | "lg"; className?: string }) {
  const large = size === "lg";
  return (
    <span aria-hidden="true" className={cn("relative inline-flex shrink-0 items-center rounded-full border transition-colors",
      large ? "h-9 w-16" : "h-7 w-12",
      on ? "border-primary bg-primary" : "border-input/70 bg-muted", className)}>
      <span className={cn("absolute rounded-full bg-card shadow-sm transition-transform",
        large ? "size-7" : "size-5",
        on ? (large ? "translate-x-[1.9375rem]" : "translate-x-[1.4375rem]") : "translate-x-[0.1875rem]")} />
    </span>
  );
}
