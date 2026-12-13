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
        question: `What would “${match[0]}” mean for this project?`,
        quote: line,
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
      question: "Which deliverables should we include?",
    });
  }

  return { source, items, engine: "local" };
}

const rawSamples = [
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
