// The sign-in gate — F3.
//
// Nobody sees a bill until we know who they are. The owner's reason is practical rather than security-led:
// an optional floating button gets ignored, and then every interaction is logged against nobody and the
// call sheet's "Tom — Mar 3" has no Tom.
//
// THIS GATES THE UI ONLY. The Worker independently rejects every unauthenticated /api request, so this is
// the front door, not the boundary. Flip REQUIRE_SIGN_IN in config.ts to lift it for testing; org data stays
// protected either way because the server does not care what the browser decided.

import { useEffect, useRef, useState } from "react";
import { APP_NAME, REQUIRE_SIGN_IN } from "../config";
import { initSignIn, whenSignInLoads, useAuthReady, useIdentity } from "../state/auth";
import { hasInviteInHash } from "../state/team";
import { STATE } from "../states";

export function SignInGate({ children }: { children: React.ReactNode }) {
  const identity = useIdentity();
  // Whether we have asked the server for an existing session yet. Until we have, show neither the app nor the
  // button: a signed-in person must not see "Sign in" flash on every load (state/auth.ts restoreSession).
  const ready = useAuthReady();
  const slot = useRef<HTMLDivElement | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const open = !REQUIRE_SIGN_IN || !!identity;

  useEffect(() => {
    if (open || !ready || !slot.current) return;
    let alive = true;
    initSignIn(slot.current).catch((e) => {
      // Surfaced, never swallowed. A blocked script must SAY so — a gate that shows a dead button teaches
      // the user the product is broken rather than that sign-in is unavailable.
      console.error("sign-in unavailable:", e);
      if (alive) setFailed(e?.message || "Sign-in is unavailable right now.");
    });
    return () => { alive = false; };
  }, [open, ready, failed]);
  useEffect(() => (failed && !open ? whenSignInLoads(() => setFailed(null)) : undefined), [failed, open]);

  if (open) return <>{children}</>;
  if (!ready) {
    return (
      <div className="gate">
        <div className="gate-panel">
          <h1 className="gate-h">{APP_NAME}</h1>
          <p className="gate-p">Checking your sign-in…</p>
        </div>
      </div>
    );
  }

  return (
    <div className="gate">
      <div className="gate-panel">
        <h1 className="gate-h">{APP_NAME}</h1>
        {/* An invite link (#invite=...) waits in the address bar through sign-in; TeamGate redeems it after. */}
        <p className="gate-p">{hasInviteInHash()
          ? `You've been invited to the ${STATE.name} team. Sign in with Google to accept.`
          : "Sign in to continue."}</p>
        {failed ? (
          <>
            <p className="gate-err">{failed}</p>
            <p className="gate-hint">
              Sign-in usually fails here because a browser extension or network is blocking Google. Nothing is
              wrong with your account.
            </p>
          </>
        ) : (
          <div ref={slot} className="gate-btn" />
        )}
        <p className="gate-hint">Used for legislative advocacy optimization.</p>
      </div>
    </div>
  );
}
