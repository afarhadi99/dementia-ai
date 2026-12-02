import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { palette } from "@/components/ui";
import { DeviceSessionProvider, useDeviceSession } from "@/lib/device-session";

function Routes() {
  const { device } = useDeviceSession();
  return <>
    <StatusBar style="dark" />
    <Stack screenOptions={{
      headerStyle: { backgroundColor: palette.page }, headerTintColor: palette.text,
      headerShadowVisible: false, contentStyle: { backgroundColor: palette.page },
    }}>
      <Stack.Screen name="index" options={{ title: "Daylily" }} />
      <Stack.Protected guard={!!device?.household.consent}>
        <Stack.Screen name="people" options={{ title: "My people" }} />
        <Stack.Screen name="memories" options={{ title: "My memories" }} />
      </Stack.Protected>
    </Stack>
  </>;
}

export default function Layout() {
  return <DeviceSessionProvider><Routes /></DeviceSessionProvider>;
}
