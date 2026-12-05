import { createRoot } from "react-dom/client";
import { MotionConfig } from "motion/react";
import "../src/onboarding.css";
import { IntroFilm } from "../src/components/IntroFilm";
document.documentElement.dataset.motion = "on";
createRoot(document.getElementById("root")!).render(<MotionConfig reducedMotion="never"><IntroFilm onDone={() => undefined} /></MotionConfig>);
