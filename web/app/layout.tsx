import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Daylily · Your conversation companion",
  description: "A voice conversation prototype using one fictional family profile.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
