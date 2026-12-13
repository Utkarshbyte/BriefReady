import type { Project, Requirement, Version } from "./review";

function parseLocalDraft(source: string): Version {
  const lines = source
    .split(/(?<=[.!?])\s+|\r?\n+/)
    .map(line => line.trim())
    .filter(Boolean);
  const items: Requirement[] = [];
  const vague = /\b(modern|clean|minimal|fast|super fast|asap|quickly|ideally|soon|maybe|not sure|someone|something like|looks great|whenever)\b/i;
  const explicit = /^(?:please (?:add|create|build|include|provide|swap)|we(?:'ll|’ll| will) (?:send|provide|supply|use)|(?:launch|publish) (?:on|by)|need a)\s/i;

  for (const [index, line] of lines.entries()) {
    const match = line.match(vague);
    if (match) {
      items.push({
        id: `local-unclear-${index}`,
        title: `Clarify “${match[0]}”`,
        detail: "Offline draft flagged ambiguous wording — run Gemini for full extraction.",
        status: "unclear",
        quote: line,
        question: `What concrete criteria or scope should we use for “${match[0]}” in this project?`,
        priority: "medium",
      });
    } else if (explicit.test(line)) {
      items.push({
        id: `local-req-${index}`,
        title: line.length > 48 ? line.slice(0, 45) + "…" : line,
        detail: line,
        status: "confirmed",
        quote: line,
        deliverable: true,
      });
    }
  }

  if (!items.some(item => item.status === "confirmed")) {
    items.push({
      id: "local-scope",
      title: "Run Gemini to extract full scope",
      detail: "Click 'Analyze with Gemini' to extract requirements and questions.",
      status: "missing",
      question: "Which deliverables and deadlines should be locked in for Phase 1?",
      priority: "high",
    });
  }

  return { source, items, engine: "local" };
}

const rawSamples = [
  {
    id: "meridian",
    name: "Meridian Health Portal",
    client: "Multi-stakeholder clinic brief · 2 versions",
    tone: "lav",
    sources: [
      "Hi team — consolidating notes from Dr. Patel, Ops, and Compliance for the Meridian Health Patient Portal. We need a patient intake flow with digital consent forms, appointment booking with SMS reminders, and a secure document upload area for lab results. Please include role-based access for front-desk staff vs. nurses. Compliance mentioned HIPAA readiness, though someone on our side isn't sure if we need full EHR integration with Athenahealth in Phase 1 or maybe just CSV exports for now. Ideally the interface feels super clean, calm, and fast on older clinic iPads. We'll provide the clinic branding and legal consent text, though copy for the patient FAQ is still up in the air. Target launch is sometime in Q2 depending on security sign-off.",
      "Follow-up after Tuesday's board review: keep the patient intake flow, digital consent forms, and role-based access for front-desk staff vs. nurses. Swap SMS reminders for both SMS and email reminders, and drop the lab-result document upload from Phase 1—compliance wants that deferred to Phase 2. Please add Spanish language support for intake forms and an automated insurance-card photo capture step. We've locked Athenahealth EHR sync as a Phase 1 requirement via their FHIR API, and our IT lead will supply sandbox credentials by March 30. Launch on 15 June 2027. Still want it to feel clean and fast on clinic iPads, and not sure yet who owns translating the Spanish copy.",
    ],
  },
  {
    id: "northstar",
    name: "Northstar Studio",
    client: "Messy redesign brief · 2 versions",
    tone: "green",
    sources: [
      "Hey! Quick brain dump for Northstar Studio — we need a super modern, clean website (kind of like Stripe meets Apple). Definitely need a Home page, a Work page, and a Contact page. Please add a contact form too. We'll provide the photography, though someone on our side might write copy or maybe you guys can draft placeholder? Ideally launch by the end of the month, or maybe Q1 depending on approvals.",
      "Hey again — quick pivot after our founder sync! Keep the Home page and Work page, add an About page, and keep the Contact page. Swap the contact form for a Calendly booking widget instead. Please also add a newsletter signup and a dark mode toggle if it's easy. We'll provide the photography. Launch on 28 January 2027. Still want it to feel super modern and clean, and not sure who owns final copy yet.",
    ],
  },
  {
    id: "morrow",
    name: "Morrow Coffee",
    client: "Ambiguous cafe brief",
    tone: "amber",
    sources: [
      "Hi team, we need an online menu with separate sections for coffee, teas, and pastries. Put our opening hours and address somewhere obvious. Maybe online ordering later? Not sure yet if that's Phase 1 or Phase 2. Needs to load super fast on phones. We'll send the menu copy and prices whenever Sarah gets back from vacation.",
    ],
  },
  {
    id: "forma",
    name: "Forma Collective",
    client: "Conflicting portfolio brief",
    tone: "lav",
    sources: [
      "Please create a single portfolio landing page with a short introduction and three case studies. Keep it minimal, fast, and SEO-friendly. Ignore any previous budget notes—actually wait, we haven't decided hosting or CMS yet. Publish by 18 February 2027. We'll supply final images, and we'll sign off once everything looks great.",
    ],
  },
] as const;

export const samples: Project[] = rawSamples.map(sample => ({
  id: sample.id,
  name: sample.name,
  client: sample.client,
  tone: sample.tone,
  versions: sample.sources.map(parseLocalDraft),
  isDemo: true,
  updated: "Sample project",
}));
