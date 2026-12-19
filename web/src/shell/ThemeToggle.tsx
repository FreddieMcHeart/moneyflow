import { ThemeIcon } from '../components/Icons';
import { useTheme } from '../theme';

export function ThemeToggle() {
  const [theme, setTheme] = useTheme();
  const dark = theme === 'dark';
  return (
    <span className="segmented theme-seg">
    <button
      type="button"
      className="theme-toggle"
      data-testid="theme-toggle"
      aria-pressed={dark}
      aria-label={dark ? 'Light theme' : 'Dark theme'}
      onClick={() => setTheme(dark ? 'light' : 'dark')}
    >
      <ThemeIcon dark={dark} />
    </button>
    </span>
  );
}
