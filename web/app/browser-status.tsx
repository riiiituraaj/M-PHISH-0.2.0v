"use client";

import { useState, useEffect } from "react";
import { useSession } from "../components/auth";
import { request } from "../lib/api";

export function Connection() {
  const { user } = useSession();
  const [state, setState] = useState("Checking account connection…");
  useEffect(() => {
    if (!user) return;
    let current = true;
    request<{ authorized: boolean }>("/api/v1/browser/connections")
      .then((data) => {
        if (current)
          setState(
            data.authorized
              ? "An extension has account access. Open its toolbar icon to check protection on this device."
              : "No active browser authorization. You can use local protection without connecting.",
          );
      })
      .catch(() => {
        if (current)
          setState(
            "Account connection status unavailable. Check the extension on this device.",
          );
      });
    return () => {
      current = false;
    };
  }, [user]);
  return (
    <p role="status">
      {user
        ? state
        : "Open the extension from your browser toolbar to see protection status on this device."}
    </p>
  );
}
