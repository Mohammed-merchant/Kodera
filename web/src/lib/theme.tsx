"use client";

import { createContext, useContext, useEffect } from "react";

import { useMediaQuery, useStoredValue } from "@/lib/stored";

export type ThemeChoice = "light" | "dark" | "system";
const KEY = "kd-theme";

// Runs before the first paint (inlined in the root layout) so there is no light flash in dark mode.
export const THEME_BOOT_SCRIPT = `(function(){try{var t=localStorage.getItem("${KEY}")||"system";var d=t==="dark"||(t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.classList.toggle("dark",d)}catch(e){}})()`;

const ThemeContext = createContext<{
  choice: ThemeChoice;
  resolved: "light" | "dark";
  setChoice: (c: ThemeChoice) => void;
}>({ choice: "system", resolved: "light", setChoice: () => {} });

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [choice, setChoice] = useStoredValue<ThemeChoice>(KEY, "system");
  const systemDark = useMediaQuery("(prefers-color-scheme: dark)");
  const resolved = choice === "dark" || (choice === "system" && systemDark) ? "dark" : "light";

  // Keep the <html> class in step with the choice (an external system: the DOM).
  useEffect(() => {
    document.documentElement.classList.toggle("dark", resolved === "dark");
  }, [resolved]);

  return <ThemeContext value={{ choice, resolved, setChoice }}>{children}</ThemeContext>;
}

export const useTheme = () => useContext(ThemeContext);
