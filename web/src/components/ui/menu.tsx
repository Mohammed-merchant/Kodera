"use client";

import { DropdownMenu as D, Tooltip as Tip } from "radix-ui";

import { cn } from "@/lib/cn";

export function Tooltip({ content, children, side = "top" }: {
  content: React.ReactNode;
  children: React.ReactElement;
  side?: "top" | "right" | "bottom" | "left";
}) {
  return (
    <Tip.Root delayDuration={300}>
      <Tip.Trigger asChild>{children}</Tip.Trigger>
      <Tip.Portal>
        <Tip.Content
          side={side}
          sideOffset={6}
          className="z-50 max-w-64 rounded-md bg-ink px-2 py-1 text-xs text-bg shadow-float"
        >
          {content}
        </Tip.Content>
      </Tip.Portal>
    </Tip.Root>
  );
}

export const TooltipProvider = Tip.Provider;
export const Menu = D.Root;
export const MenuTrigger = D.Trigger;

export function MenuContent({ className, align = "end", ...props }: React.ComponentProps<typeof D.Content>) {
  return (
    <D.Portal>
      <D.Content
        align={align}
        sideOffset={6}
        className={cn("z-50 min-w-48 rounded-lg border border-border bg-surface p-1 shadow-float", className)}
        {...props}
      />
    </D.Portal>
  );
}

export function MenuItem({ className, danger, ...props }: React.ComponentProps<typeof D.Item> & { danger?: boolean }) {
  return (
    <D.Item
      className={cn(
        "flex h-8 cursor-pointer select-none items-center gap-2 rounded-md px-2 text-base outline-none",
        "data-[highlighted]:bg-sunken data-[disabled]:opacity-50 [&_svg]:size-4 [&_svg]:text-ink-3",
        danger ? "text-err" : "text-ink",
        className,
      )}
      {...props}
    />
  );
}

export function MenuLabel({ className, ...props }: React.ComponentProps<typeof D.Label>) {
  return <D.Label className={cn("px-2 py-1.5 text-xs text-ink-3", className)} {...props} />;
}

export const MenuSeparator = () => <D.Separator className="my-1 h-px bg-border" />;
export const MenuRadioGroup = D.RadioGroup;

export function MenuRadioItem({ className, children, ...props }: React.ComponentProps<typeof D.RadioItem>) {
  return (
    <D.RadioItem
      className={cn(
        "flex h-8 cursor-pointer select-none items-center gap-2 rounded-md px-2 text-base text-ink outline-none",
        "data-[highlighted]:bg-sunken data-[state=checked]:font-medium",
        className,
      )}
      {...props}
    >
      <span className="grid size-4 place-items-center">
        <D.ItemIndicator>
          <span className="block size-1.5 rounded-full bg-accent" />
        </D.ItemIndicator>
      </span>
      {children}
    </D.RadioItem>
  );
}
