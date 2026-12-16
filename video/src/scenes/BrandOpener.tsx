import { interpolate, useCurrentFrame } from "remotion";

const clamp = {
  extrapolateLeft: "clamp" as const,
  extrapolateRight: "clamp" as const,
};

const routeSegments = [
  [
    { x: 190, y: 765 },
    { x: 420, y: 650 },
    { x: 530, y: 850 },
    { x: 760, y: 735 },
  ],
  [
    { x: 760, y: 735 },
    { x: 990, y: 620 },
    { x: 1120, y: 640 },
    { x: 1300, y: 735 },
  ],
  [
    { x: 1300, y: 735 },
    { x: 1500, y: 840 },
    { x: 1650, y: 795 },
    { x: 1740, y: 685 },
  ],
] as const;

const bezierPoint = (
  start: { x: number; y: number },
  control1: { x: number; y: number },
  control2: { x: number; y: number },
  end: { x: number; y: number },
  progress: number,
) => {
  const inverse = 1 - progress;
  return {
    x:
      inverse ** 3 * start.x +
      3 * inverse ** 2 * progress * control1.x +
      3 * inverse * progress ** 2 * control2.x +
      progress ** 3 * end.x,
    y:
      inverse ** 3 * start.y +
      3 * inverse ** 2 * progress * control1.y +
      3 * inverse * progress ** 2 * control2.y +
      progress ** 3 * end.y,
  };
};

type RouteSample = { x: number; y: number; distance: number };
const routeSamples: RouteSample[] = [];

for (let segmentIndex = 0; segmentIndex < routeSegments.length; segmentIndex++) {
  const segment = routeSegments[segmentIndex];

  for (let sampleIndex = segmentIndex === 0 ? 0 : 1; sampleIndex <= 100; sampleIndex++) {
    const point = bezierPoint(
      segment[0],
      segment[1],
      segment[2],
      segment[3],
      sampleIndex / 100,
    );
    const previous = routeSamples[routeSamples.length - 1];
    routeSamples.push({
      ...point,
      distance: previous
        ? previous.distance + Math.hypot(point.x - previous.x, point.y - previous.y)
        : 0,
    });
  }
}

const pointOnRoute = (progress: number) => {
  const lastSample = routeSamples[routeSamples.length - 1];
  const targetDistance = progress * lastSample.distance;
  const nextIndex = Math.max(
    1,
    routeSamples.findIndex((sample) => sample.distance >= targetDistance),
  );
  const previous = routeSamples[nextIndex - 1];
  const next = routeSamples[nextIndex];
  const segmentProgress =
    (targetDistance - previous.distance) / (next.distance - previous.distance);

  return {
    x: previous.x + (next.x - previous.x) * segmentProgress,
    y: previous.y + (next.y - previous.y) * segmentProgress,
  };
};

export const BrandOpener: React.FC = () => {
  const frame = useCurrentFrame();
  const sceneOpacity = interpolate(frame, [0, 14, 108, 120], [0, 1, 1, 0], clamp);
  const titleOpacity = interpolate(frame, [20, 42], [0, 1], clamp);
  const titleOffset = interpolate(frame, [20, 42], [28, 0], clamp);
  const routeProgress = interpolate(frame, [12, 88], [0, 1], clamp);
  const destinationOpacity = interpolate(routeProgress, [0.92, 1], [0, 0.9], clamp);
  const vessel = pointOnRoute(routeProgress);
  const gridOpacity = interpolate(frame, [0, 50], [0.18, 0.48], clamp);

  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        overflow: "hidden",
        color: "#eaf3ff",
        backgroundColor: "#07111f",
        backgroundImage:
          "radial-gradient(ellipse at 50% 42%, rgba(19, 58, 83, 0.54), transparent 58%), linear-gradient(135deg, #07111f 0%, #091827 52%, #06111d 100%)",
        fontFamily: "Inter, 'Segoe UI', sans-serif",
        opacity: sceneOpacity,
      }}
    >
      <svg
        aria-hidden
        viewBox="0 0 1920 1080"
        style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}
      >
        <g stroke="#70a7c7" strokeWidth="1">
          {Array.from({ length: 17 }, (_, index) => (
            <line
              key={`vertical-${index}`}
              x1={index * 120}
              y1="0"
              x2={index * 120}
              y2="1080"
              opacity={gridOpacity * 0.34}
            />
          ))}
          {Array.from({ length: 10 }, (_, index) => (
            <line
              key={`horizontal-${index}`}
              x1="0"
              y1={index * 120}
              x2="1920"
              y2={index * 120}
              opacity={gridOpacity * 0.34}
            />
          ))}
        </g>
        <path
          d="M190 765 C420 650 530 850 760 735 C990 620 1120 640 1300 735 C1500 840 1650 795 1740 685"
          fill="none"
          stroke="#54d6c6"
          strokeWidth="3"
          pathLength="1000"
          strokeDasharray="1000"
          strokeDashoffset={1000 * (1 - routeProgress)}
          opacity="0.74"
        />
        <path
          d="M190 765 C420 650 530 850 760 735 C990 620 1120 640 1300 735 C1500 840 1650 795 1740 685"
          fill="none"
          stroke="#54d6c6"
          strokeWidth="16"
          pathLength="1000"
          strokeDasharray="1000"
          strokeDashoffset={1000 * (1 - routeProgress)}
          opacity="0.07"
        />
        <circle cx="190" cy="765" r="7" fill="#54d6c6" opacity="0.9" />
        <circle
          cx="1740"
          cy="685"
          r="7"
          fill="#54d6c6"
          opacity={destinationOpacity}
        />
        <circle
          cx={vessel.x}
          cy={vessel.y}
          r="7"
          fill="#ffffff"
          stroke="#54d6c6"
          strokeWidth="4"
        />
        <circle
          cx={vessel.x}
          cy={vessel.y}
          r="18"
          fill="none"
          stroke="#54d6c6"
          strokeWidth="2"
          opacity="0.45"
        />
        <text
          x="190"
          y="812"
          fill="#8ca9bb"
          fontSize="17"
          letterSpacing="3"
          opacity="0.84"
        >
          AIS TRACK
        </text>
        <text
          x="1740"
          y="730"
          fill="#8ca9bb"
          fontSize="17"
          textAnchor="end"
          letterSpacing="3"
          opacity={destinationOpacity}
        >
          MARITIME INSIGHT
        </text>
      </svg>

      <div
        style={{
          position: "absolute",
          top: 72,
          left: 92,
          display: "flex",
          alignItems: "center",
          gap: 18,
          opacity: titleOpacity,
        }}
      >
        <svg aria-hidden width="48" height="56" viewBox="0 0 48 56">
          <path
            d="M24 3 43 10v16c0 12-7 21-19 27C12 47 5 38 5 26V10L24 3Z"
            fill="none"
            stroke="#54d6c6"
            strokeWidth="2.5"
          />
          <path
            d="M13 29h22M17 23l7-9 7 9M24 14v20"
            fill="none"
            stroke="#d7f4f1"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        <div>
          <div
            style={{
              fontSize: 17,
              fontWeight: 700,
              letterSpacing: 4,
              color: "#d8e9f4",
            }}
          >
            AEGISMAR
          </div>
          <div
            style={{
              marginTop: 6,
              fontSize: 12,
              letterSpacing: 2.4,
              color: "#7894a8",
            }}
          >
            MARITIME DATA SYSTEM
          </div>
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          top: 340,
          left: 0,
          right: 0,
          textAlign: "center",
          opacity: titleOpacity,
          transform: `translateY(${titleOffset}px)`,
        }}
      >
        <div
          style={{
            marginBottom: 20,
            color: "#6fe0d2",
            fontSize: 16,
            fontWeight: 600,
            letterSpacing: 5,
          }}
        >
          FROM AIS DATA TO
        </div>
        <div
          style={{
            fontSize: 104,
            fontWeight: 650,
            letterSpacing: -5,
            lineHeight: 1.04,
            textShadow: "0 12px 48px rgba(0, 0, 0, 0.35)",
          }}
        >
          Maritime insight
        </div>
        <div
          style={{
            marginTop: 24,
            color: "#a9bfce",
            fontSize: 25,
            fontWeight: 400,
            letterSpacing: 0.3,
          }}
        >
          Reproducible analysis of historical vessel data
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 92,
          right: 92,
          bottom: 62,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          color: "#7894a8",
          fontSize: 13,
          fontWeight: 600,
          letterSpacing: 2.5,
          opacity: titleOpacity,
        }}
      >
        <span>HISTORICAL AIS</span>
        <span>DATA  /  METHODS  /  EVIDENCE</span>
      </div>
    </div>
  );
};
