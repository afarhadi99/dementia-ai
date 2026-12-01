import type { Metadata } from "next";
import { ClosingCta } from "@/components/landing/closing-cta";
import { Families } from "@/components/landing/families";
import { Faq } from "@/components/landing/faq";
import { Hero } from "@/components/landing/hero";
import { HowItWorks } from "@/components/landing/how-it-works";
import { Principles } from "@/components/landing/principles";
import { Privacy } from "@/components/landing/privacy";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";

export const metadata: Metadata = {
  title: { absolute: "Daylily — a patient conversation companion for memory loss" },
  description:
    "Daylily is a voice and text conversation companion for people living with memory loss. Families add the people and stories that matter, approve medication reminder wording, and stay in control of what is shared.",
};

export default function Home() {
  return (
    <>
      <SiteHeader />
      <main id="main">
        <Hero />
        <HowItWorks />
        <Families />
        <Principles />
        <Privacy />
        <Faq />
        <ClosingCta />
      </main>
      <SiteFooter />
    </>
  );
}
