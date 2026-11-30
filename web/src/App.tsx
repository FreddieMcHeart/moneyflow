import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { Route, Routes } from 'react-router-dom';
import { MonthsScreen } from './screens/Months';
import { TransactionsScreen } from './screens/Transactions';
import { ThisCycleScreen } from './screens/ThisCycle';
import { Headline } from './shell/Headline';
import { MobileTabBar } from './shell/MobileTabBar';
import { Sidebar } from './shell/Sidebar';

export default function App() {
  const [client] = useState(() => new QueryClient());
  return (
    <QueryClientProvider client={client}>
      <div className="app">
        <Sidebar />
        <main className="main">
          <Routes>
            <Route path="/" element={<ThisCycleScreen />} />
            <Route path="/months" element={<MonthsScreen />} />
            <Route path="/transactions" element={<TransactionsScreen />} />
            <Route path="/plan" element={<Headline title="Coming in MF-10/T4" />} />
            <Route path="/categories" element={<Headline title="Coming in MF-10/T4" />} />
          </Routes>
        </main>
        <MobileTabBar />
      </div>
    </QueryClientProvider>
  );
}
