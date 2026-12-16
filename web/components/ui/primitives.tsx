import clsx from "clsx";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { AnimatedNumber } from "./AnimatedNumber";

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
    <section className={clsx("rounded-2xl border border-line bg-panel shadow-lift", className)}>
      {(title || action) && (
        <header className="flex items-start justify-between gap-3 px-5 pt-4">
          <div>
            {title && <h2 className="text-[14px] font-medium text-ink">{title}</h2>}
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
        "inline-flex items-center justify-center gap-2 rounded-[10px] font-medium select-none",
        "transition-[transform,background-color,border-color,color,box-shadow] duration-200 ease-out-expo",
        "active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100",
        size === "sm" ? "h-8 px-3 text-[13px]" : "h-9 px-4 text-sm",
        variant === "primary" &&
          "bg-ink text-bg shadow-[0_0_0_1px_rgb(255_255_255/0.1),0_8px_24px_-12px_rgb(165_184_255/0.6)] hover:bg-white",
        variant === "secondary" &&
          "border border-line-strong bg-panel-2 text-ink hover:border-white/25 hover:bg-[#1b1b1e]",
        variant === "ghost" && "text-muted hover:bg-panel-2 hover:text-ink",
        variant === "danger" && "border border-seed/40 text-seed hover:bg-seed/10",
        className,
      )}
    />
  );
}

export function StatRow({ label, value, hint }: { label: ReactNode; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-line py-2.5 last:border-0">
      <span className="text-[13px] text-muted">{label}</span>
      <span className="text-[14px] font-medium text-ink tabular-nums">
        {typeof value === "number" ? <AnimatedNumber value={value} /> : value}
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
    <div className={clsx("rounded-2xl border border-dashed border-line-strong p-5", className)}>
      <p className="text-[14px] font-medium text-ink">{title}</p>
      {children && <div className="mt-2 text-[13px] leading-relaxed text-muted">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ProgressBar({ value, tone = "accent" }: { value: number; tone?: "accent" | "seed" }) {
  return (
    <div className="relative h-1 overflow-hidden rounded-full bg-white/[0.06]">
      <div
        className={clsx(
          "h-full rounded-full transition-[width] duration-500 ease-out-expo",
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
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4" data-section={section}>
      <div className="max-w-3xl">
        <h1 className="flex items-center gap-3 text-[26px] leading-[1.15] font-semibold tracking-[-0.03em] text-ink sm:text-[32px]">
          {icon && (
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-line-strong bg-panel text-accent [&_svg]:h-5 [&_svg]:w-5">
              {icon}
            </span>
          )}
          {title}
        </h1>
        {description && (
          <p className="mt-3 max-w-[68ch] text-[15px] leading-relaxed text-muted">{description}</p>
        )}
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
