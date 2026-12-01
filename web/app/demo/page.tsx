import type { Metadata } from "next";
import { ConversationHome } from "@/components/conversation-home";
import { SiteFooter } from "@/components/site-footer";

export const metadata: Metadata = {
  title: "Try the demo",
  description: "Talk with Daylily using June's fictional profile. No account needed.",
};

export default function DemoPage() {
  return <>
    <ConversationHome />
    <SiteFooter />
  </>;
}
