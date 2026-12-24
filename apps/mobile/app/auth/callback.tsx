import { useRouter } from "expo-router";
import { useEffect } from "react";

import { Loading } from "@/ui";

/** Android opens this address when Google or Apple is done; the sign-in screen underneath
 * finishes the work, so this only steps aside. */
export default function Callback() {
  const router = useRouter();
  useEffect(() => {
    if (router.canGoBack()) router.back();
    else router.replace("/");
  }, [router]);
  return <Loading />;
}
