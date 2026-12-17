import { ClientFrame } from "./frame";

// The dashboard waits for the signed-in user before showing a page (client-side session), so
// navigations into it are allowed to block: tell Next.js not to expect an instant static shell.
export const instant = false;

export default function Layout({ children }: { children: React.ReactNode }) {
  return <ClientFrame>{children}</ClientFrame>;
}
