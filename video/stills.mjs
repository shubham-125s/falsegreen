// The 7 storyboard stills, one per scene, from the same composition as the MP4.
import { execSync } from "node:child_process";

const frames = { "1-calm": 120, "2-doubt": 225, "3-blind": 330, "4-scan": 500, "5-reveal": 780, "6-proof": 930, "7-end": 1125 };
for (const [name, frame] of Object.entries(frames)) {
  execSync(`npx remotion still Explainer stills/${name}.png --frame=${frame}`, { stdio: "inherit" });
}
