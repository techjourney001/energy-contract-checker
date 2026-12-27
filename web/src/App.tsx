import { useCallback, useEffect, useMemo, useState } from "react";
import { type Call, client, type Me, type SignIn } from "./api";
import { AuditPage } from "./AuditPage";
import { BillsPage } from "./BillsPage";
import { ClaimsPage } from "./ClaimsPage";
import { ContractPage } from "./ContractPage";
import { ContractsPage } from "./ContractsPage";
import { SignInPage } from "./SignInPage";

const PAGES = { contracts: "Contracts", bills: "Bills", claims: "Claims", audit: "Audit log" };
const STORED = "sign-in"; // for this browser tab only

function useHash() {
  const read = () => window.location.hash.replace(/^#\/?/, "") || "contracts";
  const [hash, setHash] = useState(read);
  useEffect(() => {
    const changed = () => setHash(read());
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);
  return hash;
}

export function App() {
  const [who, setWho] = useState<SignIn | null>(() => JSON.parse(sessionStorage.getItem(STORED) ?? "null"));
  const [me, setMe] = useState<Me | null>(null);
  const [problem, setProblem] = useState("");
  const call = useMemo<Call | null>(() => who && client(who), [who]);

  const signOut = useCallback(() => {
    sessionStorage.removeItem(STORED);
    setWho(null);
    setMe(null);
  }, []);
  const refreshMe = useCallback(() => {
    call?.<Me>("/me").then(setMe, (error: Error) => {
      setProblem(error.message);
      signOut();
    });
  }, [call, signOut]);
  useEffect(refreshMe, [refreshMe]);

  if (!call || !who) {
    return (
      <SignInPage
        problem={problem}
        onSignIn={(chosen) => {
          sessionStorage.setItem(STORED, JSON.stringify(chosen));
          setProblem("");
          setWho(chosen);
        }}
      />
    );
  }
  return me ? <Desk call={call} me={me} refreshMe={refreshMe} signOut={signOut} /> : <p className="page">Loading…</p>;
}

function Desk({ call, me, refreshMe, signOut }: { call: Call; me: Me; refreshMe: () => void; signOut: () => void }) {
  const [page = "contracts", id] = useHash().split("/");
  return (
    <>
      <header>
        <a className="brand" href="#/contracts">
          Energy bill desk
        </a>
        <nav aria-label="Pages">
          {Object.entries(PAGES).map(([name, title]) => (
            <a key={name} href={`#/${name}`} aria-current={page === name || (page === "contract" && name === "contracts") ? "page" : undefined}>
              {title}
            </a>
          ))}
        </nav>
        <div className="who">
          <span>
            <strong>{me.name}</strong>, {me.role}
          </span>
          <button className="link" onClick={signOut}>
            Change person
          </button>
        </div>
      </header>
      <main className="page">
        {page === "contract" && id ? (
          <ContractPage key={id} call={call} me={me} id={Number(id)} onSpent={refreshMe} />
        ) : page === "bills" ? (
          <BillsPage call={call} contract={id ? Number(id) : null} />
        ) : page === "claims" ? (
          <ClaimsPage call={call} me={me} />
        ) : page === "audit" ? (
          <AuditPage call={call} />
        ) : (
          <ContractsPage call={call} />
        )}
      </main>
      <footer>
        Model {me.model} · ${me.spent_today_usd.toFixed(2)} of ${me.daily_limit_usd.toFixed(2)} used today
      </footer>
    </>
  );
}
