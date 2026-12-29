import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
} from "react";
import styles from "./ui.module.css";

export function Section({
  title,
  description,
  actions,
  children,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className={styles.section}>
      <div className={styles.sectionHead}>
        <div>
          <h2 className={styles.sectionTitle}>{title}</h2>
          {description && <p className={styles.sectionDesc}>{description}</p>}
        </div>
        {actions}
      </div>
      <div className={styles.sectionBody}>{children}</div>
    </section>
  );
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <label className={styles.field}>
      <span className={styles.label}>{label}</span>
      {children}
      {hint && <span className={styles.hint}>{hint}</span>}
    </label>
  );
}

/** A slider with a few named levels, for use in a Field. */
export function Slider({
  levels,
  value,
  onChange,
}: {
  levels: readonly string[];
  /** Index into `levels`. */
  value: number;
  onChange: (level: number) => void;
}) {
  return (
    <span className={styles.slider}>
      <input
        type="range"
        min={0}
        max={levels.length - 1}
        step={1}
        value={value}
        aria-valuetext={levels[value]}
        onChange={(e) => onChange(Number(e.currentTarget.value))}
      />
      <span className={styles.sliderLevels} aria-hidden="true">
        {levels.map((level, i) => (
          <span key={level} className={i === value ? styles.sliderCurrent : undefined}>
            {level}
          </span>
        ))}
      </span>
    </span>
  );
}

/** A checkbox with its label on the right and an optional hint below. */
export function Toggle({
  label,
  hint,
  checked,
  disabled,
  onChange,
}: {
  label: string;
  hint?: ReactNode;
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <div className={styles.field}>
      <label className={styles.toggle}>
        <input
          type="checkbox"
          checked={checked}
          disabled={disabled}
          onChange={(e) => onChange(e.currentTarget.checked)}
        />
        {label}
      </label>
      {hint && <span className={styles.hint}>{hint}</span>}
    </div>
  );
}

export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  const { className, ...rest } = props;
  return <input {...rest} className={`${styles.input} ${className ?? ""}`} />;
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  const { className, ...rest } = props;
  return <select {...rest} className={`${styles.input} ${className ?? ""}`} />;
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "default";
};

export function Button({ variant = "default", className, ...props }: ButtonProps) {
  const variantClass = variant === "primary" ? styles.buttonPrimary : "";
  return (
    <button {...props} className={`${styles.button} ${variantClass} ${className ?? ""}`} />
  );
}

export function Badge({
  tone,
  children,
}: {
  tone: "ok" | "err" | "muted";
  children: ReactNode;
}) {
  const toneClass =
    tone === "ok" ? styles.badgeOk : tone === "err" ? styles.badgeErr : styles.badgeMuted;
  return <span className={`${styles.badge} ${toneClass}`}>{children}</span>;
}

export function Banner({
  tone = "info",
  children,
}: {
  tone?: "info" | "ok" | "err";
  children: ReactNode;
}) {
  const toneClass =
    tone === "ok" ? styles.bannerOk : tone === "err" ? styles.bannerErr : styles.bannerInfo;
  return <div className={`${styles.banner} ${toneClass}`}>{children}</div>;
}

export function Row({ children }: { children: ReactNode }) {
  return <div className={styles.row}>{children}</div>;
}
