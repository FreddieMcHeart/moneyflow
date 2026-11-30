import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Route, Routes } from 'react-router-dom';
import { getMeta } from './api';
import { CategoriesScreen } from './screens/Categories';
import { MonthsScreen } from './screens/Months';
import { PlanScreen } from './screens/Plan';
import { TransactionsScreen } from './screens/Transactions';
import { ThisCycleScreen } from './screens/ThisCycle';
import { Headline } from './shell/Headline';
import { MobileTabBar } from './shell/MobileTabBar';
import { Sidebar } from './shell/Sidebar';

function Shell() {
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta });
  const toReviewCount = meta.data?.to_review_count ?? 0;
  return (
    <div className="app">
      <Sidebar toReviewCount={toReviewCount} />
      <main className="main">
        <Routes>
          <Route path="/" element={<ThisCycleScreen />} />
          <Route path="/months" element={<MonthsScreen />} />
          <Route path="/transactions" element={<TransactionsScreen />} />
          <Route path="/plan" element={<PlanScreen />} />
          <Route path="/categories" element={<CategoriesScreen />} />
        </Routes>
      </main>
      <MobileTabBar toReviewCount={toReviewCount} />
    </div>
  );
}

export default function App() {
  const [client] = useState(() => new QueryClient());
  return (
    <QueryClientProvider client={client}>
      <Shell />
    </QueryClientProvider>
  );
}
