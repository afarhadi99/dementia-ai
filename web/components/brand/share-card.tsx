import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { ImageResponse } from "next/og";
import { logoMarkDataUri } from "@/components/brand/logo";
import { site } from "@/lib/site";

/*
  The site-wide share card (Open Graph and Twitter), rendered by next/og (Satori + Resvg).
  Satori only reads ttf/otf/woff, so this loads the static WOFF files from @fontsource rather than
  the variable woff2 files the site uses. Every element with more than one child needs display:flex.
*/

const shareCardSize = { width: 1200, height: 630 };

const fontFile = (pkg: string, file: string) => readFile(join(process.cwd(), "node_modules", "@fontsource", pkg, "files", file));

const fontsPromise = Promise.all([
  fontFile("fraunces", "fraunces-latin-500-normal.woff"),
  fontFile("fraunces", "fraunces-latin-600-normal.woff"),
  fontFile("fraunces", "fraunces-latin-500-italic.woff"),
  fontFile("atkinson-hyperlegible-next", "atkinson-hyperlegible-next-latin-400-normal.woff"),
  fontFile("atkinson-hyperlegible-next", "atkinson-hyperlegible-next-latin-700-normal.woff"),
]).then(([fraunces500, fraunces600, fraunces500Italic, atkinson400, atkinson700]) => [
  { name: "Fraunces", data: fraunces500, weight: 500 as const, style: "normal" as const },
  { name: "Fraunces", data: fraunces600, weight: 600 as const, style: "normal" as const },
  { name: "Fraunces", data: fraunces500Italic, weight: 500 as const, style: "italic" as const },
  { name: "Atkinson", data: atkinson400, weight: 400 as const, style: "normal" as const },
  { name: "Atkinson", data: atkinson700, weight: 700 as const, style: "normal" as const },
]);

const c = site.colors;
const mark = logoMarkDataUri();

function ShareCard() {
  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        position: "relative",
        overflow: "hidden",
        background: c.paper,
        color: c.ink,
        fontFamily: "Atkinson",
      }}
    >
      {/* Soft petal-coloured sun behind the letter, bleeding off the top right. */}
      <div
        style={{
          position: "absolute",
          top: -210,
          right: -170,
          width: 660,
          height: 660,
          borderRadius: 9999,
          background: `radial-gradient(circle at 45% 55%, ${c.bloomSoft} 0%, ${c.bloomSoft} 52%, rgba(246,223,203,0) 72%)`,
          display: "flex",
        }}
      />
      {/* A large, quiet bloom peeking in from the bottom right. */}
      {/* eslint-disable-next-line @next/next/no-img-element -- rendered by Satori */}
      <img
        src={mark}
        width={360}
        height={360}
        alt=""
        style={{ position: "absolute", right: -96, bottom: -132, opacity: 0.16, transform: "rotate(14deg)" }}
      />
      {/* A thin garden-green rule along the bottom edge. */}
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 14, background: c.garden, display: "flex" }} />

      {/* Left column: wordmark, headline, subline. */}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          width: 660,
          padding: "64px 0 70px 76px",
        }}
      >
        <div style={{ display: "flex", alignItems: "center" }}>
          {/* eslint-disable-next-line @next/next/no-img-element -- rendered by Satori */}
          <img src={mark} width={60} height={60} alt="" />
          <div style={{ marginLeft: 16, fontFamily: "Fraunces", fontWeight: 600, fontSize: 44, letterSpacing: -1.4, lineHeight: 1 }}>
            Daylily
          </div>
        </div>

        <div
          style={{
            display: "flex",
            flexDirection: "column",
            fontFamily: "Fraunces",
            fontWeight: 500,
            fontSize: 84,
            lineHeight: 1.02,
            letterSpacing: -2.6,
          }}
        >
          <div style={{ display: "flex" }}>Someone to</div>
          <div style={{ display: "flex" }}>talk to,&nbsp;<span style={{ fontStyle: "italic", color: c.bloomInk }}>every</span></div>
          <div style={{ display: "flex" }}>single day.</div>
        </div>

        <div style={{ display: "flex", fontSize: 27, lineHeight: 1.4, color: c.muted, maxWidth: 540 }}>
          A patient conversation companion for people living with memory loss.
        </div>
      </div>

      {/* Right column: a printed letter from the sample conversation. */}
      <div style={{ display: "flex", flex: 1, alignItems: "center", justifyContent: "center", paddingRight: 64 }}>
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            width: 410,
            padding: "38px 40px 34px",
            background: c.card,
            border: `2px solid ${c.border}`,
            borderRadius: 28,
            boxShadow: "0 24px 48px rgba(23,35,28,0.10), 0 2px 6px rgba(23,35,28,0.06)",
            transform: "rotate(-2.5deg)",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", fontSize: 17, fontWeight: 700, letterSpacing: 2.4, color: c.bloomInk }}>
            <div style={{ display: "flex", width: 10, height: 10, borderRadius: 9999, background: c.bloom, marginRight: 12 }} />
            TUESDAY MORNING
          </div>
          <div
            style={{
              display: "flex",
              marginTop: 22,
              fontFamily: "Fraunces",
              fontStyle: "italic",
              fontWeight: 500,
              fontSize: 35,
              lineHeight: 1.22,
              letterSpacing: -0.6,
            }}
          >
            “Good morning, June. Maya says the tomatoes are nearly ripe. Shall we talk about the garden?”
          </div>
          <div style={{ display: "flex", height: 2, background: c.border, marginTop: 28, marginBottom: 18 }} />
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: 19, color: c.muted }}>
            <div style={{ display: "flex", fontWeight: 700, color: c.garden }}>Daylily</div>
            <div style={{ display: "flex" }}>sample conversation</div>
          </div>
        </div>
      </div>
    </div>
  );
}

export async function renderShareCard() {
  return new ImageResponse(<ShareCard />, { ...shareCardSize, fonts: await fontsPromise });
}
