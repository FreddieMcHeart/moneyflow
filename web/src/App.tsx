import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Route, Routes } from 'react-router-dom';
import { ApiError, getMeta } from './api';
import { SignInGate } from './components/SignInGate';
import { setBaseCurrency } from './format';
import { useTexts } from './i18n';
import { AccountsScreen } from './screens/Accounts';
import { CategoriesScreen } from './screens/Categories';
import { MonthsScreen } from './screens/Months';
import { PlanScreen } from './screens/Plan';
import { PeopleScreen } from './screens/People';
import { TransactionsScreen } from './screens/Transactions';
import { ThisCycleScreen } from './screens/ThisCycle';
import { MobileTabBar } from './shell/MobileTabBar';
import { NotLive } from './shell/NotLive';
import { Sidebar } from './shell/Sidebar';
import { PeopleLink } from './shell/PeopleLink';
import { SidebarBalances } from './shell/SidebarBalances';
import { ThemeToggle } from './shell/ThemeToggle';
import { usePeople } from './usePeople';

function Shell() {
  const t = useTexts();
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta });
  // set during render: the pages below read it while they render
  if (meta.data) setBaseCurrency(meta.data.base_currency ?? 'UAH');
  const toReviewCount = (meta.data?.to_review_count ?? 0) + (meta.data?.waiting_salaries?.length ?? 0);
  const owner = meta.data?.me?.people === true;
  const people = usePeople(owner);
  // undefined: no People link at all
  const waiting = owner ? (people.data?.filter((p) => p.listed && p.role === 'waiting').length ?? 0) : undefined;
  return (
    <>
      <NotLive mark={meta.data?.not_live} />
      <div className="app">
        <Sidebar toReviewCount={toReviewCount} waiting={waiting} balances={<SidebarBalances />} version={meta.data?.version} />
        <main className="main">
          <header className="topbar">
            <div className="brand"><span className="logo" aria-hidden="true">{t.app.logo}</span>{t.app.name}</div>
            {waiting === undefined ? null : <PeopleLink waiting={waiting} />}
            <ThemeToggle />
          </header>
          <Routes>
            <Route path="/" element={<ThisCycleScreen />} />
            <Route path="/months" element={<MonthsScreen />} />
            <Route path="/transactions" element={<TransactionsScreen />} />
            <Route path="/plan" element={<PlanScreen />} />
            <Route path="/categories" element={<CategoriesScreen />} />
            <Route path="/accounts" element={<AccountsScreen />} />
            <Route path="/people" element={meta.isPending ? null : owner ? <PeopleScreen /> : <ThisCycleScreen />} />
          </Routes>
          {meta.data?.version ? <p className="app-version">{t.app.version(meta.data.version)}</p> : null}
        </main>
        <MobileTabBar toReviewCount={toReviewCount} />
      </div>
    </>
  );
}

// 401, 403 and 404 (no such month, no open cycle) are answers, not transient faults: retry other errors up to 3 times.
const ANSWERS = [401, 403, 404];
const retry = (failures: number, error: Error) => !(error instanceof ApiError && ANSWERS.includes(error.status)) && failures < 3;

export default function App() {
  // Data younger than this isn't loaded again on focus or page change, so every write must make stale what it changes.
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry, staleTime: 60_000 } } }));
  return (
    <QueryClientProvider client={client}>
      <SignInGate onSignedIn={() => void client.invalidateQueries()}>
        <Shell />
      </SignInGate>
    </QueryClientProvider>
  );
}
