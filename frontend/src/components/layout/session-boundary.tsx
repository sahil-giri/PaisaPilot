"use client";

import { useEffect, useRef, type ReactNode } from "react";

export function SessionBoundary({ children, expiresAt }: { children: ReactNode; expiresAt: number }) {
  const content = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const conceal = () => {
      if (content.current) content.current.hidden = true;
    };
    const expire = () => {
      conceal();
      window.location.replace("/login?expired=1");
    };
    const checkExpiry = () => {
      if (Date.now() >= expiresAt) expire();
    };
    const restore = (event: PageTransitionEvent) => {
      if (event.persisted) window.location.reload();
    };
    const timer = window.setTimeout(expire, Math.max(0, expiresAt - Date.now()));
    document.addEventListener("visibilitychange", checkExpiry);
    window.addEventListener("pageshow", restore);
    window.addEventListener("pagehide", conceal);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", checkExpiry);
      window.removeEventListener("pageshow", restore);
      window.removeEventListener("pagehide", conceal);
    };
  }, [expiresAt]);

  return <div ref={content}>{children}</div>;
}
