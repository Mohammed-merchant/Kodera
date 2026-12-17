import { AuthAside } from "./aside";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
      <AuthAside />
      <main className="flex items-center justify-center px-5 py-12">
        <div className="w-full max-w-[380px]">{children}</div>
      </main>
    </div>
  );
}
