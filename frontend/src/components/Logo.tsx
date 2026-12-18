export function RingLogo({ size = 44, hole = "#0F1B16" }: { size?: number; hole?: string }) {
  const inner = Math.round(size * 0.77);
  return (
    <div
      style={{
        width: size,
        height: size,
        borderRadius: "50%",
        background: "conic-gradient(from 200deg, #8FBBA6, #4C7A66, #DDEEE3, #8FBBA6)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        flex: "none",
      }}
    >
      <div style={{ width: inner, height: inner, borderRadius: "50%", background: hole }} />
    </div>
  );
}

export function Orb() {
  return (
    <div className="orb" aria-hidden="true">
      <div className="orb-spin" />
      <div className="orb-hole" />
    </div>
  );
}
