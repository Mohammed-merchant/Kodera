"use client";

// Date picking (react-day-picker v10, its styles replaced by our tokens). Used by the date-range
// filters; the appointments day/week/month view is its own component (Phase 5).
import { ChevronLeft, ChevronRight } from "lucide-react";
import { DayPicker, type DayPickerProps } from "react-day-picker";

import { cn } from "@/lib/cn";

export function Calendar({ className, ...props }: DayPickerProps) {
  return (
    <DayPicker
      showOutsideDays
      className={cn("p-3 text-base", className)}
      classNames={{
        months: "flex flex-wrap gap-6",
        month: "grid gap-3",
        month_caption: "flex h-8 items-center justify-center",
        caption_label: "text-base font-medium text-ink",
        nav: "absolute inset-x-3 top-3 flex justify-between",
        button_previous: "grid size-8 place-items-center rounded-md text-ink-2 hover:bg-sunken",
        button_next: "grid size-8 place-items-center rounded-md text-ink-2 hover:bg-sunken",
        month_grid: "border-collapse",
        weekdays: "flex",
        weekday: "w-9 text-center font-mono text-xs font-normal uppercase text-ink-3",
        week: "mt-1 flex",
        day: "size-9 p-0 text-center",
        day_button: cn(
          "size-9 rounded-md text-base tabular text-ink transition-colors duration-[140ms]",
          "hover:bg-sunken focus-visible:outline-2 focus-visible:outline-ring",
        ),
        today: "font-semibold [&>button]:text-accent-text",
        selected: "[&>button]:bg-ink [&>button]:text-bg [&>button]:hover:bg-ink",
        range_start: "rounded-l-md bg-sunken",
        range_end: "rounded-r-md bg-sunken",
        range_middle: "bg-sunken [&>button]:!bg-transparent [&>button]:!text-ink",
        outside: "[&>button]:text-ink-3 opacity-60",
        disabled: "opacity-40",
        hidden: "invisible",
      }}
      components={{
        Chevron: ({ orientation }) =>
          orientation === "left" ? <ChevronLeft className="size-4" aria-hidden /> : <ChevronRight className="size-4" aria-hidden />,
      }}
      {...props}
    />
  );
}
