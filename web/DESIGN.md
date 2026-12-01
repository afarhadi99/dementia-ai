# Daylily design direction

**Aesthetic: "Letters from the garden."** Daylily is a patient conversation companion for people living with memory loss and the families who care for them. The interface should feel like warm paper, good ink and a garden at golden hour: editorial, calm, dignified and unmistakably human. It must never look like a generic AI startup page.

**Differentiation anchor (visible on every key screen):** large soft Fraunces headlines on warm paper, set with generous space; conversation shown like a printed letter or transcript with real quotes; and the daylily bloom (orange) used sparingly as the one bright note, mostly through the logo mark and small highlights.

## Audience and accessibility (non-negotiable)

- Older adults, some with memory loss or low vision, plus adult children and caregivers on phones.
- Body text at least 17px (the base is 1.0625rem) and line-height 1.6. Never use thin or light weights for text.
- Touch targets at least 44px tall (`h-11` or more). Primary actions `h-12`.
- Contrast: text meets WCAG AA. `--bloom` (#d9622b) is for marks, decoration and large display text only. Use `text-bloom-ink` for orange text.
- Visible focus (a global 3px garden-green outline already exists, so don't remove outlines). Keyboard order follows reading order. Respect `prefers-reduced-motion` (handled globally, but don't rely on motion to convey meaning).
- Plain words: "Sign in", not "Log in to your workspace". No jargon, no hype.

## Tokens (defined in `app/globals.css`; use Tailwind classes, don't hard-code hex)

| Role | Class | Notes |
| --- | --- | --- |
| Paper background | `bg-background` / `bg-paper` | #f5efe3 |
| Deeper paper band | `bg-paper-deep` | alternate sections |
| Card | `bg-card` | #fbf7ee |
| Ink text | `text-foreground` | #17231c |
| Muted text | `text-muted-foreground` | AA on paper |
| Garden green (primary actions) | `bg-primary` / `text-primary` | #24412f |
| Soft green tint | `bg-garden-soft` | |
| Bloom orange | `bg-bloom` / `fill-bloom` | decoration only |
| Orange text | `text-bloom-ink` | |
| Petal tint | `bg-bloom-soft` / `bg-accent` | |
| Sun gold | `bg-sun` | tiny accents only |
| Night section | `bg-night text-night-foreground` | one dark band max per page; `text-night-muted` for secondary |
| Borders | `border-border` | |

Utilities: `page-width` (content column), `paper-grain` (subtle texture overlay for large paper areas), `font-display-soft` (Fraunces at SOFT 100 for big display headings), `eyebrow` (small uppercase orange label).

Radii: cards `rounded-2xl` / `rounded-3xl`. Primary buttons on marketing pages are pill-shaped (`rounded-full`); in forms and the app, use the default button radius.

## Typography

- Display and headings: Fraunces (`font-heading`, `font-display-soft` for hero-scale). Large, tight leading (1.0–1.1), slight negative tracking. Italic Fraunces is available for a single emphasized word per headline. Use it sparingly.
- Body and UI: Atkinson Hyperlegible Next (`font-sans`, default). Bold (700) for labels and buttons.
- Scale on marketing pages: hero clamp ~3rem→5.5rem, section titles ~2.25rem→3.25rem, lead paragraphs 1.25rem.

## Layout and composition

- Asymmetric, editorial grids, not three identical feature cards in a row. Mix one large and two small blocks, offset images and pull-quotes.
- Generous whitespace (`py-20 md:py-28` sections). Max line length ~65ch for body copy.
- Use the real sample photo `/maya-in-the-garden.webp` (960×640, Maya holding tomatoes) where imagery helps. Don't invent stock photos and don't hotlink external images.
- Shapes: soft organic blobs or petal shapes in CSS/SVG are fine as quiet background accents. No neon gradients, no glassmorphism, no purple, no emoji, no fake logos of press or customers, no fake testimonials or statistics, no "AI sparkles" icon.

## Motion

One gentle entrance on the hero (fade/rise, ≤600ms) and quiet hover states. Use CSS only (tw-animate-css is available). Nothing loops forever except a very subtle "listening/speaking" indicator in the conversation UI.

## Components

- Use shadcn/ui primitives from `components/ui` (button, card, accordion, tabs, sheet, dialog, drawer, field, input, label, checkbox, radio-group, select, badge, alert, separator, textarea). Don't run the shadcn CLI. If you need another primitive, write it locally in your own files.
- Shared chrome: `components/site-header.tsx` (`<SiteHeader />` for marketing; `<SiteHeader nav={false} actions={...} />` for app areas) and `components/site-footer.tsx`. Logo: `components/brand/logo.tsx` (`<Logo />`, `<LogoMark />`).
- Icons: lucide-react, stroke 1.75, always `aria-hidden` when decorative.

## Routes

| Route | Purpose |
| --- | --- |
| `/` | Marketing landing page |
| `/demo` | Sample companion with June's fictional profile, no account |
| `/signup` | Create a household (owner sign-up) |
| `/signin` | Sign in |
| `/setup?view=pair` · `invite` · `recovery` | Pair a companion device · join as a caregiver · reset a password with a recovery code. `/setup` with no view redirects to `/signup`; `view=login` redirects to `/signin`. |
| `/companion`, `/companion/memories` | The person's companion (signed in or paired) |
| `/household`, `/household/medications`, `/household/phone` | Caregiver and owner management |

## Voice and copy

Warm, plain, respectful. Speak to two readers: the person ("Daylily is here to talk whenever you like") and the family ("You stay in control of what Daylily knows"). Be honest that this is a prototype: Daylily is not a medical device, gives no medical advice, and doesn't infer whether medication was taken. Never promise outcomes ("slows memory loss") or invent data.
