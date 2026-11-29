import type { CycleScreen } from '../api';
import type { View } from '../format';

export type ThisCycleProps = {
  data: CycleScreen;
  view: View;
};

// Desktop layout, given data.
export function ThisCycle(props: ThisCycleProps) {
  void props;
  return null;
}

// Data wrapper: reads ?currency=, fetches /api/cycle through react-query, renders QueryState,
// picks the mobile layout when (max-width: 639px) matches.
export function ThisCycleScreen() {
  return null;
}
