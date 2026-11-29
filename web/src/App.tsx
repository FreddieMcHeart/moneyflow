import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { Route, Routes } from 'react-router-dom';
import { CurrencyToggle } from './shell/CurrencyToggle';
import { Headline } from './shell/Headline';
import { MobileTabBar } from './shell/MobileTabBar';
import { Sidebar } from './shell/Sidebar';

function ThisCyclePlaceholder() {
  // step 6 builds the screen; the toggle sits beside its headline, as in the design
  return (
    <>
      <Headline title="This cycle" />
      <CurrencyToggle />
    </>
  );
}

export default function App() {
  const [client] = useState(() => new QueryClient());
  return (
    <QueryClientProvider client={client}>
      <div className="app">
        <Sidebar />
        <main className="main">
          <Routes>
            <Route path="/" element={<ThisCyclePlaceholder />} />
            <Route path="/months" element={<Headline title="Coming in MF-10/T3" />} />
            <Route path="/transactions" element={<Headline title="Coming in MF-10/T3" />} />
            <Route path="/plan" element={<Headline title="Coming in MF-10/T4" />} />
            <Route path="/categories" element={<Headline title="Coming in MF-10/T4" />} />
          </Routes>
        </main>
        <MobileTabBar />
      </div>
    </QueryClientProvider>
  );
}
