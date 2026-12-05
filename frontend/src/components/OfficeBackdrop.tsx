/** The office scene behind a page, as in design 07: dimmed so the cards stay readable. */
export function OfficeBackdrop() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10">
      <img src="/assets/studio/backgrounds/office.webp" alt="" className="h-full w-full object-cover opacity-70" />
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_50%_35%,rgba(5,14,28,0.25)_0%,rgba(5,14,28,0.62)_60%,rgba(5,14,28,0.85)_100%)]" />
    </div>
  );
}
