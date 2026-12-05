"use client";

// The animated backdrop (@shadergradient/react). Loaded only in the browser by Backdrop.tsx.
// lightType "3d" on purpose: the "env" lighting downloads HDR files from an external host.
// Reduced motion: the gradient is drawn once and stays still.
import { ShaderGradient, ShaderGradientCanvas } from "@shadergradient/react";
import { useSyncExternalStore } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";
const subscribe = (cb: () => void) => {
  const m = window.matchMedia(QUERY);
  m.addEventListener("change", cb);
  return () => m.removeEventListener("change", cb);
};

export default function GradientCanvas() {
  const reduce = useSyncExternalStore(subscribe, () => window.matchMedia(QUERY).matches, () => true);
  return (
    <ShaderGradientCanvas
      style={{ position: "absolute", inset: 0 }}
      pixelDensity={1}
      fov={45}
      pointerEvents="none"
      lazyLoad={false}
      powerPreference="low-power"
    >
      <ShaderGradient
        control="props"
        type="waterPlane"
        animate={reduce ? "off" : "on"}
        uTime={2}
        uSpeed={0.08}
        uStrength={1.4}
        uDensity={1.2}
        uFrequency={3.5}
        uAmplitude={0}
        color1="#1f7a5c"
        color2="#0a1520"
        color3="#2b4a8a"
        brightness={1.1}
        reflection={0.1}
        grain="off"
        lightType="3d"
        cDistance={3.4}
        cPolarAngle={80}
        cAzimuthAngle={180}
        positionX={0}
        positionY={0}
        positionZ={0}
        rotationX={50}
        rotationY={0}
        rotationZ={-60}
        enableTransition={false}
      />
    </ShaderGradientCanvas>
  );
}
