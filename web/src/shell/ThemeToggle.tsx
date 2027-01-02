import { ThemeIcon } from '../components/Icons';
import { useTexts } from '../i18n';
import { useTheme } from '../theme';

export function ThemeToggle() {
  const t = useTexts();
  const [theme, setTheme] = useTheme();
  const dark = theme === 'dark';
  return (
    <span className="segmented theme-seg">
    <button
      type="button"
      className="theme-toggle"
      data-testid="theme-toggle"
      aria-pressed={dark}
      aria-label={dark ? t.theme.light : t.theme.dark}
      onClick={() => setTheme(dark ? 'light' : 'dark')}
    >
      <ThemeIcon dark={dark} />
    </button>
    </span>
  );
}
