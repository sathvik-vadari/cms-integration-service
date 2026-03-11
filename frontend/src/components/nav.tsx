"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

export function Nav() {
  const pathname = usePathname();

  return (
    <nav className="border-b border-neutral-800/60 sticky top-0 z-50 bg-neutral-950/80 backdrop-blur-sm">
      <div className="max-w-6xl mx-auto px-6 h-14 flex items-center justify-between">
        <Link href="/" className="flex items-center gap-3">
          <div className="w-7 h-7 rounded-lg bg-blue-600 flex items-center justify-center text-xs font-bold">
            HC
          </div>
          <span className="text-sm font-semibold tracking-tight text-neutral-100">
            HelloCounsel
          </span>
          <span className="text-xs text-neutral-600 hidden sm:inline">
            CMS Integration Service
          </span>
        </Link>

        <div className="flex items-center gap-1">
          <NavLink href="/" active={pathname === "/"}>
            Firms
          </NavLink>
          <NavLink href="/firms/new" active={pathname === "/firms/new"}>
            + Add Firm
          </NavLink>
        </div>
      </div>
    </nav>
  );
}

function NavLink({
  href,
  active,
  children,
}: {
  href: string;
  active: boolean;
  children: React.ReactNode;
}) {
  return (
    <Link
      href={href}
      className={`px-3 py-1.5 rounded-lg text-sm transition-colors ${
        active
          ? "bg-neutral-800 text-neutral-100"
          : "text-neutral-400 hover:text-neutral-200 hover:bg-neutral-800/50"
      }`}
    >
      {children}
    </Link>
  );
}
