// Layout for the Privacy and Terms pages. Their text describes how the product works today;
// it is a starting point for a lawyer's review, not legal advice.
import { MarketingMotion } from "./motion";
import { Container } from "./sections";

export function LegalPage({ title, updated, sections }: { title: string; updated: string; sections: [string, string[]][] }) {
  return (
    <MarketingMotion>
    <section className="pb-24 pt-32 lg:pt-40">
      <Container className="grid max-w-3xl gap-10">
        <header className="grid gap-3">
          <h1 data-split data-split-now className="font-display text-[clamp(2.4rem,5vw,3.75rem)] leading-tight text-ink">{title}</h1>
          <p className="text-base text-ink-3">Last updated {updated}</p>
        </header>
        {sections.map(([h, paras]) => (
          <section key={h} data-reveal className="grid gap-3">
            <h2 className="text-lg font-semibold text-ink">{h}</h2>
            {paras.map((p) => <p key={p} className="text-md leading-relaxed text-ink-2">{p}</p>)}
          </section>
        ))}
      </Container>
    </section>
    </MarketingMotion>
  );
}
