import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-xl px-4 py-20 text-center">
      <p className="text-5xl" aria-hidden>🧭</p>
      <h1 className="mt-4 font-display text-2xl font-semibold">This page is not here</h1>
      <p className="mt-2 text-muted">The place may no longer be listed, or the link is wrong.</p>
      <Link href="/search" className="mt-6 inline-block rounded-lg bg-blue px-5 py-2.5 font-semibold text-white">Search stays</Link>
    </div>
  );
}
