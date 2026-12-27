import { useState } from "react";

/** Runs one request at a time and keeps the message of a failed one. */
export function useAction() {
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  const run = async (name: string, action: () => Promise<unknown>) => {
    setBusy(name);
    setProblem("");
    try {
      await action();
    } catch (error) {
      setProblem((error as Error).message);
    }
    setBusy("");
  };
  return { busy, problem, run };
}
