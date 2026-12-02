import type { ReactNode } from "react";
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View, type TextInputProps } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

export const palette = {
  page: "#faf7ef", card: "#fffdf7", text: "#21382f", muted: "#515e54",
  strong: "#254d3d", light: "#e7f0e6", rust: "#934a33", peach: "#f8e6dc", line: "#dccfbf",
};

export function Screen({ children }: { children: ReactNode }) {
  const safe = useSafeAreaInsets();
  return <ScrollView contentInsetAdjustmentBehavior="automatic" keyboardShouldPersistTaps="handled"
    style={styles.screen} contentContainerStyle={[styles.screenContent, { paddingBottom: Math.max(28, safe.bottom + 14) }]}>
    <View style={styles.column}>{children}</View>
  </ScrollView>;
}

export function Card({ children, tint = false }: { children: ReactNode; tint?: boolean }) {
  return <View style={[styles.card, tint && styles.tint]}>{children}</View>;
}

export function Heading({ children }: { children: ReactNode }) {
  return <Text accessibilityRole="header" style={styles.heading}>{children}</Text>;
}

export function Title({ children }: { children: ReactNode }) {
  return <Text accessibilityRole="header" style={styles.title}>{children}</Text>;
}

export function Body({ children, subtle = false }: { children: ReactNode; subtle?: boolean }) {
  return <Text selectable style={[styles.body, subtle && styles.muted]}>{children}</Text>;
}

export function Notice({ children, error = false }: { children: ReactNode; error?: boolean }) {
  return <Text selectable accessibilityLiveRegion="polite" accessibilityRole={error ? "alert" : undefined}
    style={[styles.notice, error && styles.error]}>{children}</Text>;
}

export function Action({ title, onPress, disabled, secondary = false, label }: {
  title: string; onPress: () => void; disabled?: boolean; secondary?: boolean; label?: string;
}) {
  return <Pressable accessibilityRole="button" accessibilityLabel={label || title} accessibilityState={{ disabled: !!disabled }}
    disabled={disabled} onPress={onPress}
    style={({ pressed }) => [styles.action, secondary && styles.secondary, (disabled || pressed) && styles.faded]}>
    <Text style={[styles.actionText, secondary && styles.secondaryText]}>{title}</Text>
  </Pressable>;
}

export function Field({ label, ...props }: TextInputProps & { label: string }) {
  return <View style={styles.field}><Text style={styles.label}>{label}</Text>
    <TextInput {...props} accessibilityLabel={label} placeholderTextColor={palette.muted} style={styles.input} />
  </View>;
}

export const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: palette.page },
  screenContent: { paddingHorizontal: 22, paddingTop: 18 },
  column: { alignSelf: "center", width: "100%", maxWidth: 600, gap: 18 },
  card: { padding: 20, gap: 12, backgroundColor: palette.card, borderWidth: 1, borderColor: palette.line, borderRadius: 24 },
  tint: { backgroundColor: palette.light },
  heading: { color: palette.text, fontFamily: "serif", fontWeight: "600", fontSize: 25 },
  title: { color: palette.text, fontFamily: "serif", fontWeight: "600", fontSize: 36 },
  body: { color: palette.text, fontSize: 18, lineHeight: 27 },
  muted: { color: palette.muted },
  notice: { padding: 14, borderRadius: 14, overflow: "hidden", backgroundColor: palette.light, color: palette.text, fontSize: 17, lineHeight: 24 },
  error: { backgroundColor: palette.peach, color: "#723823" },
  action: { justifyContent: "center", alignItems: "center", minHeight: 56, paddingVertical: 13, paddingHorizontal: 16, borderRadius: 18, backgroundColor: palette.strong },
  actionText: { color: "white", fontSize: 18, fontWeight: "700", textAlign: "center" },
  secondary: { backgroundColor: palette.card, borderColor: "#829083", borderWidth: 1 },
  secondaryText: { color: palette.text },
  faded: { opacity: 0.58 },
  field: { gap: 6 },
  label: { color: palette.text, fontSize: 17, fontWeight: "700" },
  input: { color: palette.text, backgroundColor: palette.card, borderRadius: 14, borderColor: "#829083", borderWidth: 1, minHeight: 54, padding: 12, fontSize: 18 },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
});
