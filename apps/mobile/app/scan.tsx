import { CameraView, useCameraPermissions } from "expo-camera";
import { useRouter } from "expo-router";
import { useRef, useState } from "react";
import { Linking, View } from "react-native";

import { SITE_URL } from "@/lib/config";
import { readLink } from "@/lib/links";
import { useSession } from "@/lib/session";
import { Button, Notice, Screen, T } from "@/ui";

/** Reads the QR code on a restaurant table or a room tablet. Only Diyneco's own codes do anything. */
export default function Scan() {
  const { w } = useSession();
  const router = useRouter();
  const [permission, ask] = useCameraPermissions();
  const [bad, setBad] = useState(false);
  const done = useRef(false);
  const read = (data: string) => {
    if (done.current) return;
    const target = readLink(data, SITE_URL);
    if (!target || target.screen === "path") return setBad(true);
    done.current = true;
    if (target.screen === "table") router.replace({ pathname: "/table", params: { token: target.token } });
    else router.dismissTo({ pathname: "/my-stay", params: { code: target.code } });
  };
  return (
    <Screen>
      <T>{w.scan_text}</T>
      {bad ? <Notice tone="warn" text={w.scan_bad} /> : null}
      {!permission ? null : permission.granted ? (
        <View style={{ aspectRatio: 1, borderRadius: 20, overflow: "hidden" }}>
          <CameraView style={{ flex: 1 }} barcodeScannerSettings={{ barcodeTypes: ["qr"] }} onBarcodeScanned={(r) => read(r.data)} />
        </View>
      ) : (
        <>
          <T kind="muted">{w.camera_need}</T>
          <Button title={permission.canAskAgain ? w.allow : w.push_settings} onPress={() => void (permission.canAskAgain ? ask() : Linking.openSettings())} />
        </>
      )}
    </Screen>
  );
}
