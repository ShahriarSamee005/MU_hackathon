"use client";

// Liquid glass (liquid-glass-react) as a decorative layer BEHIND real content.
// The library reads `navigator` while rendering and centres itself with absolute positioning, so:
//  - it loads in the browser only (next/dynamic, ssr: false);
//  - the real content (links, buttons) stays in normal flow on top, always visible and accessible;
//  - the glass is sized to that content with a ResizeObserver and follows the pointer over the wrapper.
// Before it loads, and in Safari / Firefox (no SVG displacement), the CSS .glass-fallback shows instead.
import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";

const LiquidGlass = dynamic(() => import("liquid-glass-react"), { ssr: false });

export default function Glass({
  children,
  radius = 999,
  className = "",
  displacement = 48,
  elasticity = 0.12,
}: {
  children: React.ReactNode;
  radius?: number;
  className?: string;
  displacement?: number;
  elasticity?: number;
}) {
  const wrap = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);

  useEffect(() => {
    const el = content.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      setSize((s) => (s && Math.abs(s.w - width) < 0.5 && Math.abs(s.h - height) < 0.5 ? s : { w: width, h: height }));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  return (
    <div ref={wrap} className={`relative isolate inline-flex ${className}`}>
      <div aria-hidden className="glass-fallback pointer-events-none absolute inset-0" style={{ borderRadius: radius }} />
      {size && (
        <div aria-hidden className="pointer-events-none absolute inset-0">
          <LiquidGlass
            mouseContainer={wrap}
            cornerRadius={radius}
            padding="0px"
            displacementScale={displacement}
            blurAmount={0.06}
            saturation={150}
            aberrationIntensity={1.2}
            elasticity={elasticity}
            mode="standard"
            style={{ position: "absolute", top: "50%", left: "50%" }}
          >
            <div style={{ width: size.w, height: size.h }} />
          </LiquidGlass>
        </div>
      )}
      <div ref={content} className="relative z-10 inline-flex">
        {children}
      </div>
    </div>
  );
}
