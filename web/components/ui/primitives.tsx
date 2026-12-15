import clsx from "clsx";
import type { ButtonHTMLAttributes, ReactNode } from "react";

export function Card({
  title,
  subtitle,
  action,
  children,
  className,
  bodyClassName,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={clsx("rounded-xl border border-line bg-panel", className)}>
      {(title || action) && (
        <header className="flex items-start justify-between gap-3 px-5 pt-4">
          <div>
            {title && (
              <h2 className="text-[13px] font-semibold uppercase tracking-[0.08em] text-ink">
                {title}
              </h2>
            )}
            {subtitle && <p className="mt-1 text-[13px] leading-snug text-muted">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      <div className={clsx("px-5 pb-5", title || action ? "pt-3" : "pt-5", bodyClassName)}>
        {children}
      </div>
    </section>
  );
}

type Tone = "accent" | "ok" | "warn" | "seed" | "blast" | "info" | "muted";

const TONES: Record<Tone, string> = {
  accent: "border-accent/40 text-accent bg-accent/5",
  ok: "border-ok/40 text-ok bg-ok/5",
  warn: "border-warn/40 text-warn bg-warn/5",
  seed: "border-seed/40 text-seed bg-seed/5",
  blast: "border-blast/40 text-blast bg-blast/5",
  info: "border-info/40 text-info bg-info/5",
  muted: "border-line-strong text-muted bg-panel-2",
};

export function Pill({
  tone = "accent",
  dot,
  pulse,
  icon,
  children,
  className,
}: {
  tone?: Tone;
  dot?: boolean;
  pulse?: boolean;
  icon?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap",
        TONES[tone],
        className,
      )}
    >
      {icon}
      {dot && (
        <span className={clsx("h-1.5 w-1.5 rounded-full bg-current", pulse && "live-dot")} />
      )}
      {children}
    </span>
  );
}

export function Button({
  variant = "secondary",
  size = "md",
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
}) {
  return (
    <button
      {...props}
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-8 px-3 text-[13px]" : "h-9 px-4 text-sm",
        variant === "primary" && "bg-accent text-bg hover:bg-accent/90",
        variant === "secondary" &&
          "border border-line-strong bg-panel-2 text-ink hover:border-accent/50 hover:text-accent",
        variant === "ghost" && "text-muted hover:bg-panel-2 hover:text-ink",
        variant === "danger" && "border border-seed/40 text-seed hover:bg-seed/10",
        className,
      )}
    />
  );
}

export function StatRow({ label, value, hint }: { label: ReactNode; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between border-b border-line/70 py-2.5 last:border-0">
      <span className="text-[13px] text-muted">{label}</span>
      <span className="font-mono text-sm text-ink tabular-nums">
        {value}
        {hint && <span className="ml-1.5 text-[11px] text-muted">{hint}</span>}
      </span>
    </div>
  );
}

export function EmptyState({
  title,
  children,
  action,
  className,
}: {
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={clsx("rounded-xl border border-dashed border-line-strong p-5", className)}>
      <p className="text-[13px] font-semibold uppercase tracking-[0.08em] text-ink">{title}</p>
      {children && <div className="mt-2 text-[13px] leading-relaxed text-muted">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ProgressBar({ value, tone = "accent" }: { value: number; tone?: "accent" | "seed" }) {
  return (
    <div className="relative h-1 overflow-hidden rounded-full bg-line">
      <div
        className={clsx(
          "h-full rounded-full transition-[width] duration-300",
          tone === "accent" ? "bg-accent" : "bg-seed",
        )}
        style={{ width: `${Math.max(2, Math.min(100, value))}%` }}
      />
      {tone === "accent" && value < 100 && (
        <div className="scan-sweep absolute inset-y-0 w-1/3 bg-gradient-to-r from-transparent via-white/30 to-transparent" />
      )}
    </div>
  );
}

export function PageHeader({
  section,
  title,
  icon,
  description,
  actions,
}: {
  section: string;
  title: ReactNode;
  icon?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-3xl">
        <p className="text-xs font-medium uppercase tracking-[0.14em] text-muted">{section}</p>
        <h1 className="mt-2 flex items-center gap-3 text-[28px] font-semibold tracking-tight text-ink">
          {icon && <span className="text-accent">{icon}</span>}
          {title}
        </h1>
        {description && <p className="mt-2 text-[15px] leading-relaxed text-muted">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      className={clsx(
        "inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-r-transparent",
        className,
      )}
      aria-hidden
    />
  );
}
