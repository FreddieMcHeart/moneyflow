import type { ThisCycleProps } from './ThisCycle';
import { CategoriesPanel, ComingUpPanel, CycleHeadline, StatCards, ToReviewPanel } from './cyclePanels';

// Mobile layout (below 640px), given data. The tab bar is the shell's MobileTabBar.
export function ThisCycleMobile({ data, view }: ThisCycleProps) {
  return (
    <div className="cycle cycle-mobile" data-layout="mobile">
      <div className="topbar">
        <CycleHeadline data={data} view={view} />
      </div>
      <StatCards data={data} view={view} />
      <CategoriesPanel data={data} view={view} />
      <ComingUpPanel data={data} view={view} />
      <ToReviewPanel data={data} view={view} />
    </div>
  );
}
