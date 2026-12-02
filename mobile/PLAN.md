# Daylily on iOS and Android

The native app is the participant’s companion. Household setup, caregiver invitations, medication schedules and phone enrollment stay on the existing responsive website. Both clients use the same Render gateway, MongoDB Atlas household and memory, Modal conversation model, and Twilio reminder delivery.

| Phase | Deliverable | Exit check |
| --- | --- | --- |
| 1 · Pair and protect access | The household generates a one-use code on the website. The native app stores its device token in SecureStore and refreshes sharing on foreground. | A device can pair and reopen the app. Revoking it from the web clears access. An account token can’t authenticate as a native device. |
| 2 · Talk, remember and see reminders | Large Talk and Type controls, captions, optional microphone and audio playback, family photos, trusted contacts, editable memories and Today reminders. | Save a fictional detail on web, recall it in the app, then edit or forget it. A due reminder can be acknowledged once. Close the app during a recording or reply and verify that audio stops. |
| 3 · Device and accessibility pilot | Test permission denial, network interruption, locked screens, large text, VoiceOver and TalkBack on supported devices. | The participant can pair, start and stop a turn, and acknowledge or decline a reminder on physical iOS and Android devices. |
| 4 · Background alerts | Evaluate opt-in native push with registered devices and a server-side worker. Lock-screen notifications would use generic text. Keep telephone reminders as their own consented delivery channel. | Revoked tokens stop receiving alerts. A rescheduled or canceled reminder produces no stale notification. |
| 5 · Distribution and optional video | Set up signed development and internal test builds, complete privacy disclosures and pilot feedback, then evaluate a separate video experience. | Internal builds work on target hardware. Pilot participants understand the microphone, notification and data-sharing controls. |

## Development

From the repository root:

```powershell
npm ci --prefix mobile
npm run typecheck --prefix mobile
npm run android --prefix mobile
```

For iOS, run `npm run ios --prefix mobile` on macOS with Xcode. After installing the development build, start Metro with `npm start --prefix mobile`. The app defaults to the public Daylily gateway. Set `EXPO_PUBLIC_DAYLILY_URL` to a trusted HTTPS staging origin before building to use a separate environment. This value is compiled into the app and is public.

For the first test, use a fictional household. Turn on profile sharing in the website and generate a code under Devices. Enter it in the app and tap **Talk**. Grant microphone access, ask about a family detail you added, and tap **Send voice**. The gateway sends the short recording to English Whisper on Modal and returns the transcript, caption, and audio from Piper on Modal. Verify that the reply plays and matches the caption, then try **Type**. Set a reminder a few minutes ahead, leave the companion open, and use **I heard you** when it appears. Confirm the outcome under **Today** on the website. The companion can display foreground reminders in this milestone. Closed-app delivery uses the separately configured telephone service.

[Expo development builds](https://docs.expo.dev/develop/development-builds/introduction/) · [Expo Audio](https://docs.expo.dev/versions/latest/sdk/audio/) · [Expo SecureStore](https://docs.expo.dev/versions/latest/sdk/securestore/)
