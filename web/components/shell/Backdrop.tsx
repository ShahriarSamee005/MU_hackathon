"use client";

// Page backdrop: CSS gradient at once, the WebGL shader gradient fades in over it when it has loaded.
// A dark scrim on top keeps every text colour above the 4.5:1 contrast line.
import dynamic from "next/dynamic";

const GradientCanvas = dynamic(() => import("./GradientCanvas"), { ssr: false });

export default function Backdrop() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(60% 50% at 15% 0%, rgb(63 182 139 / 0.16), transparent 70%), radial-gradient(50% 45% at 90% 10%, rgb(88 166 255 / 0.12), transparent 70%), #06090d",
        }}
      />
      <div className="absolute inset-0 opacity-0 animate-[fade_1.6s_ease-out_0.2s_forwards]">
        <GradientCanvas />
      </div>
      <div
        className="absolute inset-0"
        style={{
          background:
            "linear-gradient(180deg, rgb(6 9 13 / 0.12) 0%, rgb(6 9 13 / 0.55) 40%, rgb(6 9 13 / 0.82) 100%)",
        }}
      />
    </div>
  );
}
