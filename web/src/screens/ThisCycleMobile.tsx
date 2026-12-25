import type { ThisCycleProps } from './ThisCycle';
import { CategoriesPanel, ComingUpPanel, CycleHeadline, StatCards, ToReviewPanel } from './cyclePanels';

// Mobile layout (below 640px), given data. The tab bar is the shell's MobileTabBar.
export function ThisCycleMobile({ data, view, toolbar, cards }: ThisCycleProps) {
  return (
    <div className="cycle cycle-mobile" data-layout="mobile">
      <CycleHeadline data={data} view={view} aside={toolbar} />
      {cards}
      <StatCards data={data} view={view} mobile />
      <ToReviewPanel data={data} view={view} />
      <CategoriesPanel data={data} view={view} mobile />
      <ComingUpPanel data={data} view={view} />
    </div>
  );
}
