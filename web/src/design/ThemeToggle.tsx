import { useTheme, type Theme } from "../lib/theme";
import { cx } from "../lib/cx";
import styles from "./ThemeToggle.module.css";
import { MoonIcon, SunIcon } from "./icons";

export interface ThemeToggleProps {
  theme?: Theme;
  onToggle?: () => void;
  className?: string;
}

export function ThemeToggle({ theme: controlled, onToggle, className }: ThemeToggleProps) {
  const internal = useTheme();
  const theme = controlled ?? internal.theme;
  const toggle = onToggle ?? internal.toggleTheme;
  const next = theme === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      className={cx(styles.toggle, className)}
      onClick={toggle}
      aria-label={`Switch to ${next} theme`}
      title={`Switch to ${next} theme`}
    >
      {theme === "dark" ? <SunIcon /> : <MoonIcon />}
    </button>
  );
}
