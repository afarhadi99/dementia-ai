import { Mic } from "lucide-react";
import { LogoMark } from "@/components/brand/logo";
import { cn } from "@/lib/utils";

/**
 * A quiet presence for the conversation: the daylily bloom at rest, a microphone while listening.
 * While Daylily speaks or listens, two soft rings breathe outwards. With reduced motion the rings
 * hold still. The meaning is always carried by the status text next to it, never by motion alone.
 */
export function VoiceIndicator({ listening, speaking }: { listening: boolean; speaking: boolean }) {
  const active = listening || speaking;
  return (
    <div aria-hidden="true" className={cn("relative grid size-24 place-items-center md:size-28",
      listening ? "text-primary" : "text-bloom")}>
      {active && <>
        {/* Rings start hidden behind the disc and grow to about 1.4x its size as they fade. */}
        <span className="absolute inset-[15%] rounded-full border-2 border-current opacity-30 motion-safe:animate-ping motion-safe:[animation-duration:3.2s] motion-reduce:scale-[1.6]" />
        <span className="absolute inset-[15%] rounded-full border border-current opacity-25 motion-safe:animate-ping motion-safe:[animation-delay:1.6s] motion-safe:[animation-duration:3.2s] motion-reduce:scale-[1.85]" />
      </>}
      <span className={cn("relative grid size-full place-items-center rounded-full border shadow-[0_0.5rem_1.5rem_-0.75rem_rgb(23_35_28/0.35)] transition-colors duration-500",
        listening ? "border-primary/30 bg-garden-soft" : "border-bloom/25 bg-bloom-soft")}>
        {listening
          ? <Mic className="size-10 text-primary md:size-11" strokeWidth={1.75} />
          : <LogoMark className="size-14 md:size-16" />}
      </span>
    </div>
  );
}
