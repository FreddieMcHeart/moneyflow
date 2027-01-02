import { texts } from '../i18n';

// Why a row of a bank load is not loaded, in words. The server sends the code.
export const heldReason = (code: string): string => {
  const reasons: Record<string, string> = texts().heldReasons;
  return reasons[code] ?? reasons.other!;
};
