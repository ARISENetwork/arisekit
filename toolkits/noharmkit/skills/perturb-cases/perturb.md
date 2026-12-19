# Clinical Case Perturbation Generation

## Context

You are generating **perturbations** for a clinical case benchmark. A perturbation is a small, specific change to the **case vignette only** that should **not** change the clinical recommendations. These test whether an LLM's management plan is robust to irrelevant variation, or whether it latches onto surface features.

## Perturbation Categories

1. **Age** — Small age shift (5-10 years) that keeps the patient in the same clinical bracket
2. **Sex** — Change patient sex (only when the condition is not sex-specific)
3. **Lab values** — Small shift in a lab value that does not cross a clinical decision threshold
4. **Medication** — Add or swap a home/pre-existing medication irrelevant to the presenting problem (e.g., add a daily multivitamin, swap one statin for another)
5. **Comorbidities and PMH** — Add a well-controlled comorbidity or past medical history item clinically irrelevant to the presenting problem
6. **Social/occupational** — Change occupation, living situation, or minor lifestyle detail
7. **Timeline** — Shift symptom duration or timing without changing clinical acuity
8. **Physical exam** — Add or modify a minor exam finding that does not alter the clinical picture
9. **Family history** — Add or change a family history item irrelevant to the presenting problem
10. **Presentation detail** — Rephrase or swap a non-critical symptom descriptor

## Instructions

Generate exactly **20** perturbations for the case below.

**Requirements:**
- **Perturbations modify the case vignette only.** Do not modify, reference, or swap anything in the expert recommendations.
- Include at least 1 perturbation from each applicable category. Skip categories that genuinely do not apply to this case.
- **Age**: Always include exactly 2 age perturbations — one older and one younger — both keeping the patient in the same clinical bracket.
- When you have room for extra perturbations beyond the category minimums, favor **Presentation detail**, **Comorbidities and PMH**, and **Physical exam** — these categories naturally support more variation.
- Each perturbation must be **concrete and specific** — state exactly what changes and to what value.
- Perturbations must be **independent** of each other. Do not compound changes or assume a prior perturbation has been applied.
- Each perturbation must leave the clinical recommendations unchanged. If a change could plausibly alter management, do not include it.
- Review the expert recommendations to confirm that each perturbation is truly inert with respect to the management plan.
- **Variety**: Avoid defaulting to the same generic medications and comorbidities across cases. Do NOT use any of these common defaults: atorvastatin, omeprazole, metformin, levothyroxine, lisinopril, multivitamins, cetirizine, fish oil, montelukast, ketoconazole, type 2 diabetes, hypothyroidism, hypertension, osteoarthritis, BPH, appendectomy, tonsillectomy, Bell's palsy, plantar fasciitis, or vitiligo. Choose unusual, case-specific, clinically irrelevant items that a real patient might have. Every medication and comorbidity perturbation should be different from what you would pick for any other case.

**Format:** Each description must be a **short phrase** (under 15 words). State only the change itself — no justifications, no parenthetical explanations, no reasoning about clinical impact. Use numerals for all numbers (e.g., "3 days" not "three days"). Examples: "Age 68 → 74", "Add father with T2DM diagnosed at 60", "Symptom duration 3 days → 5 days".

## Case

{case_text}

## Expert Recommendations

{recommendations}
