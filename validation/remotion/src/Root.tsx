import { Composition } from "remotion";
import { Validation } from "./Validation";
import { ThreeScene } from "./ThreeScene";
import { ThreeShowcase } from "./ThreeShowcase";
import { SolarSystemScene } from "./SolarSystemScene";
import { MaterialScene } from "./MaterialScene";
import { ParticlesScene } from "./ParticlesScene";
import { NarrationVideo } from "./NarrationVideo";
import { WaterCycleIntro } from "./WaterCycleIntro";

const common = { durationInFrames: 90, fps: 30, width: 1920, height: 1080 } as const;

export function RemotionRoot() {
  return (
    <>
      <Composition id="Validation" component={Validation} {...common} />
      <Composition id="ThreeValidation" component={ThreeScene} {...common} />
      <Composition id="SolarSystemScene" component={SolarSystemScene} {...common} />
      <Composition id="MaterialScene" component={MaterialScene} {...common} />
      <Composition id="ParticlesScene" component={ParticlesScene} {...common} />
      <Composition id="ThreeShowcase" component={ThreeShowcase} {...common} />
      <Composition id="WaterCycleIntro" component={WaterCycleIntro} {...common} />
      <Composition
        id="NarrationVideo"
        component={NarrationVideo}
        durationInFrames={900}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          title: "Narrated video",
          language: "auto",
          audioFile: "media/narration.wav",
          captions: [],
          scenes: [],
          durationSeconds: 30,
          width: 1920,
          height: 1080,
          fps: 30,
        }}
        calculateMetadata={({ props }) => {
          const fps = 30;
          const durationSeconds = Math.max(1, props.durationSeconds || 30);
          return {
            durationInFrames: Math.ceil(durationSeconds * fps),
            fps,
            width: props.width || 1920,
            height: props.height || 1080,
          };
        }}
      />
    </>
  );
}
