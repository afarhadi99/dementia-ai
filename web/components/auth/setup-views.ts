/** Access-code screens at /setup. Creating a household lives at /signup and signing in at /signin. */
export type SetupView = "pair" | "invite" | "recovery";

export const setupViews: readonly SetupView[] = ["pair", "invite", "recovery"];
