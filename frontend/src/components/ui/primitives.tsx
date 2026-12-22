import * as RTooltip from "@radix-ui/react-tooltip";
import * as RTabs from "@radix-ui/react-tabs";
import * as RSelect from "@radix-ui/react-select";
import * as RDialog from "@radix-ui/react-dialog";
import { Check, ChevronDown, LoaderCircle, X } from "lucide-react";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

type Variant = "primary" | "secondary" | "ghost" | "danger" | "decision" | "bar";
type Size = "sm" | "md" | "lg";

const VARIANT: Record<Variant, string> = {
  primary: "bg-v600 text-white border border-v600 hover:bg-v700 hover:border-v700 font-semibold",
  secondary: "bg-sheet text-ink-800 border border-rule-strong hover:border-ink-500",
  ghost: "bg-transparent text-ink-600 border border-transparent hover:bg-paper-2 hover:text-ink-950",
  danger: "bg-sheet text-err border border-err/50 hover:border-err",
  decision: "bg-sheet text-ink-800 border border-rule-strong hover:border-ink-500 justify-start",
  bar: "bg-bar text-bar-text border border-bar-line hover:text-white",
};
const SIZE: Record<Size, string> = { sm: "h-7 px-2.5 text-small gap-1.5", md: "h-8 px-3 text-[13px] gap-1.5", lg: "h-9 px-4 text-[13.5px] gap-2" };

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  loadingText?: string;
  icon?: ReactNode;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "md", loading, loadingText, icon, children, className, disabled, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      className={cx(
        "inline-flex items-center rounded-[6px] whitespace-nowrap transition-colors duration-[120ms] disabled:opacity-55 select-none",
        VARIANT[variant],
        SIZE[size],
        className,
      )}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <LoaderCircle size={15} strokeWidth={1.75} className="animate-spin shrink-0" aria-hidden /> : icon}
      {loading && loadingText ? loadingText : children}
    </button>
  );
});

export function Tip({ content, children, side = "top" }: { content: ReactNode; children: ReactNode; side?: "top" | "bottom" | "left" | "right" }) {
  return (
    <RTooltip.Root delayDuration={300}>
      <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
      <RTooltip.Portal>
        <RTooltip.Content
          side={side}
          sideOffset={6}
          collisionPadding={8}
          className="z-50 max-w-[320px] rounded-[4px] bg-ink-950 px-2.5 py-1.5 text-small text-white shadow-[var(--shadow-pop)]"
        >
          {content}
          <RTooltip.Arrow className="fill-ink-950" />
        </RTooltip.Content>
      </RTooltip.Portal>
    </RTooltip.Root>
  );
}

export const TooltipProvider = RTooltip.Provider;

export function Tabs({ value, onValueChange, tabs, children, className, extra }: {
  value: string;
  onValueChange: (v: string) => void;
  tabs: { value: string; label: ReactNode; count?: number }[];
  children: ReactNode;
  className?: string;
  /** Controls that apply to every tab, placed at the right end of the tab row. */
  extra?: ReactNode;
}) {
  return (
    <RTabs.Root value={value} onValueChange={onValueChange} className={className}>
      <div className="flex flex-wrap items-center gap-x-4 border-b border-rule-strong">
      <RTabs.List className="flex gap-1" aria-label="Sections">
        {tabs.map((t) => (
          <RTabs.Trigger
            key={t.value}
            value={t.value}
            className="relative -mb-px h-10 px-3 text-[13.5px] text-ink-600 hover:text-ink-950 data-[state=active]:text-ink-950 data-[state=active]:font-semibold border-b-2 border-transparent data-[state=active]:border-v600"
          >
            {t.label}
            {t.count !== undefined && <span className="ml-1.5 num text-small text-ink-500 font-normal">{t.count}</span>}
          </RTabs.Trigger>
        ))}
      </RTabs.List>
      {extra && <div className="ml-auto py-1.5">{extra}</div>}
      </div>
      {children}
    </RTabs.Root>
  );
}

export const TabPanel = RTabs.Content;

export function Select({ value, onChange, options, label, placeholder = "Any", className }: {
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  label: string;
  placeholder?: string;
  className?: string;
}) {
  const ANY = "__any__";
  return (
    <div className={cx("flex flex-col gap-1", className)}>
      <span className="label">{label}</span>
      <RSelect.Root value={value || ANY} onValueChange={(v) => onChange(v === ANY ? "" : v)}>
        <RSelect.Trigger
          aria-label={label}
          className="inline-flex h-8 min-w-[150px] items-center justify-between gap-2 rounded-[4px] border border-rule-strong bg-sheet px-2.5 text-[13px] text-ink-800 hover:border-ink-500 data-[placeholder]:text-ink-500"
        >
          <RSelect.Value placeholder={placeholder} />
          <RSelect.Icon><ChevronDown size={14} strokeWidth={1.75} className="text-ink-500" /></RSelect.Icon>
        </RSelect.Trigger>
        <RSelect.Portal>
          <RSelect.Content position="popper" sideOffset={4} className="z-50 min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-[6px] border border-rule bg-sheet shadow-[var(--shadow-pop)]">
            <RSelect.Viewport className="p-1">
              {[{ value: ANY, label: placeholder }, ...options].map((o) => (
                <RSelect.Item
                  key={o.value}
                  value={o.value}
                  className="relative flex h-8 cursor-default select-none items-center rounded-[4px] pl-7 pr-3 text-[13px] text-ink-800 outline-none data-[highlighted]:bg-v100"
                >
                  <RSelect.ItemIndicator className="absolute left-2"><Check size={14} strokeWidth={2} /></RSelect.ItemIndicator>
                  <RSelect.ItemText>{o.label}</RSelect.ItemText>
                </RSelect.Item>
              ))}
            </RSelect.Viewport>
          </RSelect.Content>
        </RSelect.Portal>
      </RSelect.Root>
    </div>
  );
}

export function Dialog({ open, onOpenChange, title, description, children, side }: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  side?: "right";
}) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className="fixed inset-0 z-40 bg-ink-950/30" />
        <RDialog.Content
          className={cx(
            "fixed z-50 bg-paper shadow-[var(--shadow-pop)] focus:outline-none",
            side === "right"
              ? "inset-y-0 right-0 w-[min(480px,100vw)] overflow-y-auto border-l border-rule-strong anim-rise"
              : "left-1/2 top-[12vh] w-[min(560px,calc(100vw-24px))] -translate-x-1/2 rounded-[6px] border border-rule",
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b border-rule px-5 py-4">
            <div>
              <RDialog.Title className="text-h2 font-semibold">{title}</RDialog.Title>
              {description && <RDialog.Description className="mt-1 text-small text-ink-600">{description}</RDialog.Description>}
            </div>
            <RDialog.Close asChild>
              <Button variant="ghost" size="sm" aria-label="Close"><X size={16} strokeWidth={1.75} /></Button>
            </RDialog.Close>
          </div>
          <div className="px-5 py-4">{children}</div>
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

export function Field({ label, help, error, children, htmlFor }: { label: string; help?: ReactNode; error?: string | null; children: ReactNode; htmlFor?: string }) {
  return (
    <div className={cx("flex flex-col gap-1", error && "border-l-2 border-err pl-2.5")}>
      <label className="label" htmlFor={htmlFor}>{label}</label>
      {children}
      {error ? <span className="text-small text-err">{error}</span> : help ? <span className="text-small text-ink-500">{help}</span> : null}
    </div>
  );
}

export const inputCls =
  "h-8 rounded-[4px] border border-rule-strong bg-sheet px-2.5 text-[13.5px] text-ink-950 placeholder:text-ink-500 hover:border-ink-500 focus:border-v600 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-v600";
