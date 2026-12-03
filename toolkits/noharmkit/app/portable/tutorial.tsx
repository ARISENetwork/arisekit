import { useEffect, useRef, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import RubricEditor from "../harmreview/components/RubricEditor";
import RubricTutorial from "../harmreview/components/RubricTutorial";
import { TUTORIAL_RECORD, TUTORIAL_SOURCE } from "../harmreview/lib/rubric-tutorial";
import tutorialStyles from "../harmreview/components/RubricTutorial.module.css";
import "./tutorial.css";

type Mode = "choose" | "guided" | "explore";

// Escape or a click outside the card means "just let me look", so both land on the editor.
function Choice({ onPick }: { onPick: (mode: Mode) => void }): ReactNode {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  return <dialog
    aria-labelledby="choice-heading"
    className="tutorial-choice"
    ref={dialog}
    onCancel={(event) => { event.preventDefault(); onPick("explore"); }}
    onClick={(event) => { if (event.target === dialog.current) onPick("explore"); }}
  >
    <h1 id="choice-heading">NOHARM Rubric Editor</h1>
    <p>Physicians use this editor to review the rubric that grades AI answers to a clinical question. This page uses an example case. Nothing you change is saved.</p>
    <div className="tutorial-choice-actions">
      <button autoFocus className="primary" type="button" onClick={() => onPick("guided")}>Guided tutorial</button>
      <button type="button" onClick={() => onPick("explore")}>Explore the editor</button>
    </div>
  </dialog>;
}

function ExploreBar({ onGuided }: { onGuided: () => void }): ReactNode {
  return <aside aria-label="Example rubric" className={tutorialStyles.finished}>
    <p>Example case. Nothing here is saved.</p>
    <button type="button" onClick={onGuided}>Guided tutorial</button>
  </aside>;
}

function TutorialSite(): ReactNode {
  const [mode, setMode] = useState<Mode>("choose");
  if (mode === "guided") return <RubricTutorial />;
  return <RubricEditor
    caseId={TUTORIAL_RECORD.caseId}
    previewOnly
    tutorial={{ record: TUTORIAL_RECORD, source: TUTORIAL_SOURCE, overlay: () => mode === "choose" ? <Choice onPick={setMode} /> : <ExploreBar onGuided={() => setMode("guided")} /> }}
  />;
}

createRoot(document.getElementById("tutorial")!).render(
  <main className="bg-[hsl(var(--background))] text-[hsl(var(--foreground))] [color-scheme:light]"><TutorialSite /></main>,
);
