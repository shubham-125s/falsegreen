import { Composition } from "remotion";
import { Explainer, T } from "./Explainer";

export const RemotionRoot: React.FC = () => (
  <Composition
    id="Explainer"
    component={Explainer}
    durationInFrames={T.total}
    fps={30}
    width={1920}
    height={1080}
  />
);
