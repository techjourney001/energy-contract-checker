import { useEffect, useState } from "react";
import type { SignIn } from "./api";

const ROLES: Record<string, string> = {
  analyst: "Uploads contracts and bills, confirms terms and prepares claims.",
  approver: "Can do the same, and approves claims that others prepared.",
};

export function SignInPage({ problem, onSignIn }: { problem: string; onSignIn: (who: SignIn) => void }) {
  const [people, setPeople] = useState<Record<string, string>>({});
  const [key, setKey] = useState("");
  useEffect(() => {
    fetch("/api/sign-in")
      .then((r) => r.json())
      .then((r) => setPeople(r.demo_people))
      .catch(() => setPeople({}));
  }, []);
  return (
    <main className="sign-in">
      <h1>Energy bill desk</h1>
      <p>Contracts read by AI without personal data. Every bill checked by rules. Claims approved by people.</p>
      {problem && <p role="alert">{problem}</p>}
      {Object.keys(people).length > 0 && (
        <section>
          <h2>Choose a demo person</h2>
          {Object.entries(people).map(([name, role]) => (
            <button key={name} className="person" onClick={() => onSignIn({ demo: name })}>
              <strong>
                {name}, {role}
              </strong>
              <span>{ROLES[role]}</span>
            </button>
          ))}
        </section>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSignIn({ key: key.trim() });
        }}
      >
        <label>
          Personal key
          <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />
        </label>
        <button disabled={!key.trim()}>Sign in</button>
      </form>
    </main>
  );
}
