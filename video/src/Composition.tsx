import { Composition } from "remotion";
import { BrandOpener } from "./scenes/BrandOpener";

export const AegisMarCompositions: React.FC = () => {
  return (
    <Composition
      id="AegisMarOpener"
      component={BrandOpener}
      durationInFrames={120}
      fps={30}
      width={1920}
      height={1080}
    />
  );
};
