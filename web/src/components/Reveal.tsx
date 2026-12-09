import { useEffect, useRef, useState, type ElementType, type ReactNode } from "react";

// Reveals content once when it scrolls into view. CSS does the animation; this only toggles a class.
// No scroll hijacking: the page scrolls natively. Reduced-motion users (and browsers without
// IntersectionObserver) see everything immediately.
export function Reveal({ children, as: Tag = "div", className = "", delay = 0, variant = "up", onMount = false }: {
  children: ReactNode; as?: ElementType; className?: string; delay?: number; variant?: "up" | "shot"; onMount?: boolean;
}) {
  const ref = useRef<HTMLElement>(null);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const el = ref.current;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (!el || reduce || typeof IntersectionObserver === "undefined") { setShown(true); return; }
    if (onMount) { const raf = requestAnimationFrame(() => setShown(true)); return () => cancelAnimationFrame(raf); }
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setShown(true); io.disconnect(); } },
      { rootMargin: "0px 0px -10% 0px", threshold: 0.08 });
    io.observe(el);
    return () => io.disconnect();
  }, [onMount]);
  return (
    <Tag ref={ref} className={`${variant === "shot" ? "reveal-shot" : "reveal"} ${shown ? "is-visible" : ""} ${className}`}
      style={delay ? { transitionDelay: `${delay}ms` } : undefined}>
      {children}
    </Tag>
  );
}
