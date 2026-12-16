import {
  AbsoluteFill,
  interpolate,
  OffthreadVideo,
  staticFile,
  useCurrentFrame,
} from "remotion";

const clamp = {
  extrapolateLeft: "clamp" as const,
  extrapolateRight: "clamp" as const,
};

export const ProblemScene: React.FC = () => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 12, 138, 150], [0, 1, 1, 0], clamp);
  const copyOpacity = interpolate(frame, [14, 32], [0, 1], clamp);
  const copyOffset = interpolate(frame, [14, 32], [24, 0], clamp);

  return (
    <AbsoluteFill
      style={{
        overflow: "hidden",
        backgroundColor: "#07111f",
        color: "#eaf3ff",
        fontFamily: "Inter, 'Segoe UI', sans-serif",
        opacity,
      }}
    >
      <OffthreadVideo
        src={staticFile("media/map-problem.mp4")}
        muted
        style={{ width: "100%", height: "100%", objectFit: "cover" }}
      />

      <AbsoluteFill
        style={{
          background:
            "linear-gradient(90deg, transparent 38%, rgba(5, 15, 27, 0.18) 54%, rgba(5, 15, 27, 0.88) 100%), linear-gradient(0deg, rgba(5, 15, 27, 0.5), transparent 28%)",
        }}
      />

      <div
        style={{
          position: "absolute",
          top: 80,
          left: 96,
          display: "flex",
          alignItems: "center",
          gap: 12,
          padding: "14px 20px",
          border: "1px solid rgba(84, 214, 198, 0.28)",
          borderRadius: 999,
          backgroundColor: "rgba(5, 15, 27, 0.82)",
          color: "#d8e9f4",
          fontSize: 15,
          fontWeight: 650,
          letterSpacing: 3,
          opacity: copyOpacity,
        }}
      >
        <span
          style={{
            width: 9,
            height: 9,
            borderRadius: "50%",
            backgroundColor: "#54d6c6",
            boxShadow: "0 0 18px rgba(84, 214, 198, 0.7)",
          }}
        />
        THE CHALLENGE
      </div>

      <div
        style={{
          position: "absolute",
          top: 320,
          right: 96,
          width: 770,
          boxSizing: "border-box",
          padding: 48,
          border: "1px solid rgba(173, 208, 225, 0.16)",
          borderRadius: 12,
          backgroundColor: "rgba(5, 15, 27, 1)",
          boxShadow: "0 24px 80px rgba(0, 0, 0, 0.22)",
          opacity: copyOpacity,
          transform: `translateY(${copyOffset}px)`,
        }}
      >
        <div
          style={{
            fontSize: 70,
            fontWeight: 650,
            letterSpacing: -2.5,
            lineHeight: 1.08,
          }}
        >
          Busy waters.
          <br />
          Dense data.
        </div>
        <div
          style={{
            width: 88,
            height: 3,
            marginTop: 30,
            backgroundColor: "#54d6c6",
          }}
        />
        <div
          style={{
            maxWidth: 560,
            marginTop: 22,
            color: "#b4c6d3",
            fontSize: 25,
            lineHeight: 1.45,
          }}
        >
          At regional scale, vessel tracks and patterns can overlap.
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          right: 48,
          bottom: 32,
          padding: "8px 12px",
          borderRadius: 4,
          backgroundColor: "rgba(5, 15, 27, 0.72)",
          color: "#d8e5ec",
          fontSize: 14,
          letterSpacing: 0.2,
        }}
      >
        © OpenStreetMap contributors
      </div>
    </AbsoluteFill>
  );
};
