import { useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import RubricEditor from "../harmreview/components/RubricEditor";
import RubricTutorial from "../harmreview/components/RubricTutorial";
import { TUTORIAL_RECORD, TUTORIAL_SOURCE } from "../harmreview/lib/rubric-tutorial";
import tutorialStyles from "../harmreview/components/RubricTutorial.module.css";
import "./tutorial.css";

// The landing page links here with ?mode=explore for the open editor; any other visit starts the guided tutorial.
type Mode = "guided" | "explore";
const initialMode: Mode = new URLSearchParams(window.location.search).get("mode") === "explore" ? "explore" : "guided";

function ExploreBar({ onGuided }: { onGuided: () => void }): ReactNode {
  return <aside aria-label="Example rubric" className={tutorialStyles.finished}>
    <p>Example case. Nothing here is saved.</p>
    <button type="button" onClick={onGuided}>Guided tutorial</button>
    <a className="demo-back" href="../">All demos</a>
  </aside>;
}

function RubricEditorDemo(): ReactNode {
  const [mode, setMode] = useState<Mode>(initialMode);
  if (mode === "guided") return <RubricTutorial />;
  return <RubricEditor
    caseId={TUTORIAL_RECORD.caseId}
    previewOnly
    tutorial={{ record: TUTORIAL_RECORD, source: TUTORIAL_SOURCE, overlay: () => <ExploreBar onGuided={() => setMode("guided")} /> }}
  />;
}

createRoot(document.getElementById("tutorial")!).render(
  <main className="bg-[hsl(var(--background))] text-[hsl(var(--foreground))] [color-scheme:light]"><RubricEditorDemo /></main>,
);
