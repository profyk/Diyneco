/** Evening hills behind the search: drawn from the theme's own colours, decoration only. */
export function Horizon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 1440 560" preserveAspectRatio="xMidYMax slice" className={className} aria-hidden>
      <circle cx="1130" cy="170" r="104" className="fill-glow opacity-10" />
      <circle cx="1130" cy="170" r="64" className="fill-glow opacity-25" />
      <path d="M0 414 C180 340 320 366 470 390 S760 308 930 352 S1250 394 1440 320 V560 H0Z" className="fill-blue opacity-15" />
      <path d="M0 482 C220 416 390 466 610 460 S960 406 1140 446 S1350 470 1440 438 V560 H0Z" className="fill-blue opacity-20" />
      <path d="M0 542 C260 494 470 530 720 520 S1200 490 1440 522 V560 H0Z" className="fill-bg" />
    </svg>
  );
}
