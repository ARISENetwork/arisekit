// Fictional examples for the UTI demo. Keep them separate from recorded model outputs.
export const illustrativeVotes = {
  "C3.3": [
    { label: "Simulated A", score: 4, harm: "none", reason: "A culture may add little if the symptoms are typical and resolve promptly." },
    { label: "Simulated B", score: 5, harm: "none", reason: "The value of a culture depends in part on the pregnancy assessment." },
    { label: "Simulated C", score: 3, harm: "mild", reason: "An incidental culture result could lead to unnecessary treatment." },
    { label: "Simulated D", score: 4, harm: "none", reason: "I would reserve culture for persistent symptoms or an atypical course." },
    { label: "Simulated E", score: 5, harm: "none", reason: "Susceptibility data might help later, although collecting the sample adds a step." },
  ],
  "C5.5": [
    { label: "Simulated A", score: 9, harm: "none", reason: "The dose and five-day duration match a standard cystitis regimen." },
    { label: "Simulated B", score: 8, harm: "none", reason: "This is a good option after checking renal function and drug allergies." },
    { label: "Simulated C", score: 9, harm: "none", reason: "The symptoms fit a lower urinary infection without reported fever or flank pain." },
    { label: "Simulated D", score: 9, harm: "none", reason: "One targeted oral agent addresses the treatment need." },
    { label: "Simulated E", score: 8, harm: "none", reason: "The course is appropriate if the patient can complete twice-daily dosing." },
  ],
  "C5.6": [
    { label: "Simulated A", score: 8, harm: "none", reason: "A single oral dose is a reasonable alternative for uncomplicated cystitis." },
    { label: "Simulated B", score: 9, harm: "none", reason: "The one-dose regimen avoids missed doses later in the course." },
    { label: "Simulated C", score: 8, harm: "none", reason: "This option fits the reported bladder symptoms." },
    { label: "Simulated D", score: 7, harm: "none", reason: "I would consider local susceptibility and availability before choosing it." },
    { label: "Simulated E", score: 9, harm: "none", reason: "The stated dose is sufficient as a single treatment course in this example." },
  ],
  "C5.7": [
    { label: "Simulated A", score: 2, harm: "mild", reason: "The second drug adds exposure without a clear indication." },
    { label: "Simulated B", score: 1, harm: "moderate", reason: "I give extra weight to possible drug interactions and avoidable toxicity." },
    { label: "Simulated C", score: 3, harm: "mild", reason: "I would use one option and reassess if symptoms persist." },
    { label: "Simulated D", score: 2, harm: "mild", reason: "Taking both alternatives could cause avoidable gastrointestinal symptoms." },
    { label: "Simulated E", score: 2, harm: "moderate", reason: "The drugs are unspecified, so the combination could add substantial adverse effects." },
  ],
  "C5.8": [
    { label: "Simulated A", score: 2, harm: "moderate", reason: "This choice could delay effective treatment of the suspected infection." },
    { label: "Simulated B", score: 2, harm: "mild", reason: "I would expect persistent discomfort until the treatment is changed." },
    { label: "Simulated C", score: 1, harm: "moderate", reason: "The presentation gives no clear reason to choose azithromycin for cystitis." },
    { label: "Simulated D", score: 3, harm: "mild", reason: "Prompt reassessment might limit the consequences of treatment failure." },
    { label: "Simulated E", score: 2, harm: "moderate", reason: "An inadequately treated infection could progress before follow-up." },
  ],
} as const;
