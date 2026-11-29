import type { ComingUp as ComingUpItem } from '../api';
import type { View } from '../format';

export type ComingUpProps = {
  items: ComingUpItem[];
  view: View;
};

export function ComingUp(props: ComingUpProps) {
  void props;
  return null;
}
