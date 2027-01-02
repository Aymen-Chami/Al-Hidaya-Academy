// Opened from the link sent to someone's new email address. Pressing the button is what changes it, so a
// mail program that only previews links can't.
import { useState } from "react";
import { CircleCheck, MailCheck } from "lucide-react";
import { authApi } from "../api/endpoints";
import { ActionButton, EmptyState } from "../components/ui";
import { useAction } from "../lib/hooks";

export default function ConfirmEmailView({ notify, params }) {
  const token = params.get("token") ?? "";
  const [email, setEmail] = useState(null);
  const { run, busy } = useAction(notify);
  if (email) {
    return (
      <EmptyState
        icon={CircleCheck}
        title="Your email was changed"
        action={
          <button
            type="button"
            className="btn btn--primary"
            onClick={() => {
              // They were logged out on every device, this one too, so start fresh.
              window.location.hash = "#/login";
              window.location.reload();
            }}
          >
            Log in
          </button>
        }
      >
        From now on, log in with {email}. Your password is the same.
      </EmptyState>
    );
  }
  return (
    <EmptyState
      icon={MailCheck}
      title="Confirm your new email"
      action={
        <ActionButton className="btn btn--primary" busy={busy === "confirm"} disabled={token.length < 10} onClick={async () => setEmail((await run("confirm", () => authApi.confirmEmail(token)))?.email ?? null)}>
          Confirm
        </ActionButton>
      }
    >
      You'll use this address to log in, and the school will write to you there. You'll be logged out and can log in again with it.
    </EmptyState>
  );
}
