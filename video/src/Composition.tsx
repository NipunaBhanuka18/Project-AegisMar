import { Composition } from "remotion";
import { BrandOpener } from "./scenes/BrandOpener";
import { ProblemScene } from "./scenes/ProblemScene";

export const AegisMarCompositions: React.FC = () => {
  return (
    <>
      <Composition
        id="AegisMarOpener"
        component={BrandOpener}
        durationInFrames={120}
        fps={30}
        width={1920}
        height={1080}
      />
      <Composition
        id="AegisMarProblem"
        component={ProblemScene}
        durationInFrames={150}
        fps={30}
        width={1920}
        height={1080}
      />
    </>
  );
};
