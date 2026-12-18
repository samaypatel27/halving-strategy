import { useCallback, useEffect, useState } from "react";
import { api, type AccountPage, type SettingsPage, type SignalsPage } from "./api";
import { Account } from "./pages/Account";
import { Settings } from "./pages/Settings";
import { Signals } from "./pages/Signals";

const PAGES = { account: "Account", signals: "Signals", settings: "Settings" } as const;
type Page = keyof typeof PAGES;
type Data = { account: AccountPage; signals: SignalsPage; settings: SettingsPage };

const fromAddress = (): Page => {
  const hash = window.location.hash.slice(1);
  return hash in PAGES ? (hash as Page) : "account";
};

export function App() {
  const [page, setPage] = useState<Page>(fromAddress);
  const [data, setData] = useState<Partial<Data>>({});
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (which: Page) => {
    setError(null);
    try {
      const result = await api<Data[typeof which]>(`/api/${which}`);
      setData(d => ({ ...d, [which]: result }));
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    const onHash = () => setPage(fromAddress());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => { void load(page); }, [page, load]);

  function open(next: Page) {
    if (next === page) void load(next);                  // clicking the open tab refreshes it
    else window.location.hash = next;
  }

  const shown = data[page];
  return (
    <>
      <header>
        <h1>Halving strategy</h1>
        <nav>{(Object.keys(PAGES) as Page[]).map(p => (
          <button key={p} className={p === page ? "on" : ""} onClick={() => open(p)}>{PAGES[p]}</button>
        ))}</nav>
      </header>
      <main>
        {error && <div className="msg err">{error}</div>}
        {!shown ? (!error && <div className="loading">Loading…</div>)
          : page === "account" ? <Account data={shown as AccountPage} />
          : page === "signals" ? <Signals data={shown as SignalsPage} />
          : <Settings data={shown as SettingsPage} reload={() => load("settings")} />}
      </main>
    </>
  );
}
