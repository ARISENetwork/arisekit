import { useEffect, useRef, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import RubricEditor from "../harmreview/components/RubricEditor";
import RubricTutorial from "../harmreview/components/RubricTutorial";
import { TUTORIAL_RECORD, TUTORIAL_SOURCE } from "../harmreview/lib/rubric-tutorial";
import tutorialStyles from "../harmreview/components/RubricTutorial.module.css";
import "./tutorial.css";

// MAST holds the public NOHARM dataset; the newer physician-validated rubrics will be posted there too.
const RUBRICS_URL = "https://github.com/ARISENetwork/mast";

// "choose" asks for the guided tutorial or the open editor; "about" explains the example before the open editor.
type Mode = "choose" | "about" | "explore" | "guided";

// Escape or a click outside the card takes the dialog's quieter way out.
function Dialog({ heading, children, onDismiss }: { heading: string; children: ReactNode; onDismiss: () => void }): ReactNode {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
    dialog.current?.querySelector<HTMLElement>("[data-autofocus]")?.focus();
  }, []);
  return <dialog
    aria-labelledby="demo-dialog-heading"
    className="demo-dialog"
    ref={dialog}
    onCancel={(event) => { event.preventDefault(); onDismiss(); }}
    onClick={(event) => { if (event.target === dialog.current) onDismiss(); }}
  >
    <h1 id="demo-dialog-heading">{heading}</h1>
    {children}
  </dialog>;
}

function Choice({ onPick }: { onPick: (mode: Mode) => void }): ReactNode {
  return <Dialog heading="NOHARM Rubric Editor" onDismiss={() => onPick("about")}>
    <p>Physicians use this editor to review the rubric that grades AI answers to a clinical question.</p>
    <div className="demo-dialog-actions">
      <button data-autofocus className="primary" type="button" onClick={() => onPick("guided")}>Guided tutorial</button>
      <button type="button" onClick={() => onPick("about")}>Explore the editor</button>
    </div>
  </Dialog>;
}

function About({ onClose }: { onClose: () => void }): ReactNode {
  return <Dialog heading="About this example" onDismiss={onClose}>
    <p>This is a simplified, synthetic case for understanding the interface. For full physician-validated rubrics, please see the forthcoming NOHARM publication and <a href={RUBRICS_URL}>GitHub</a>.</p>
    <div className="demo-dialog-actions">
      <button data-autofocus className="primary" type="button" onClick={onClose}>Start exploring</button>
    </div>
  </Dialog>;
}

function ExploreBar({ onGuided }: { onGuided: () => void }): ReactNode {
  return <aside aria-label="Example rubric" className={tutorialStyles.finished}>
    <p>Example case. Nothing here is saved.</p>
    <button type="button" onClick={onGuided}>Guided tutorial</button>
    <a className="demo-back" href="../">All demos</a>
  </aside>;
}

function RubricEditorDemo(): ReactNode {
  const [mode, setMode] = useState<Mode>("choose");
  if (mode === "guided") return <RubricTutorial />;
  const overlay = mode === "choose" ? <Choice onPick={setMode} />
    : mode === "about" ? <About onClose={() => setMode("explore")} />
    : <ExploreBar onGuided={() => setMode("guided")} />;
  return <RubricEditor caseId={TUTORIAL_RECORD.caseId} previewOnly tutorial={{ record: TUTORIAL_RECORD, source: TUTORIAL_SOURCE, overlay: () => overlay }} />;
}

createRoot(document.getElementById("tutorial")!).render(
  <main className="bg-[hsl(var(--background))] text-[hsl(var(--foreground))] [color-scheme:light]"><RubricEditorDemo /></main>,
);
