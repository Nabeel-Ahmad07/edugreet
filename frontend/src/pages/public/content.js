// Marketing content for the public website, based on the 9 EduGreet modules.
// status: 'live' = working in the pilot, 'testing' = built and being tested, 'soon' = on the roadmap.

export const CAPABILITIES = [
  {
    icon: 'chat',
    title: 'AI-powered student assistance',
    text: 'Students get instant, accurate answers about courses, fees, schedules and policies, any time of day, taken only from your approved material.',
    points: ['Answers with sources', 'Says "I don\'t know" instead of guessing', 'Confidence score on every answer'],
  },
  {
    icon: 'channels',
    title: 'Multichannel communication',
    text: 'One assistant for the web portal, WhatsApp and phone calls. The conversation and context follow the student from one channel to the next.',
    points: ['Student web portal', 'WhatsApp Business', 'Voice calls with natural turn-taking'],
  },
  {
    icon: 'grad',
    title: 'Personalized exam preparation',
    text: 'A course-aware tutor that explains concepts from your notes, sets practice questions, finds each student\'s weak topics and builds a study plan around them.',
    points: ['Practice questions in past-paper style', 'Weak-topic tracking', 'Week-by-week study plans'],
  },
  {
    icon: 'support',
    title: 'Smarter student support',
    text: 'EduGreet handles the routine and hands the rest to the right person, with the full context, so staff spend time where it matters.',
    points: ['Escalation queue for staff', 'Knowledge-gap reports', 'Staff approve what the AI learns'],
  },
]

export const MODULES = [
  {
    icon: 'channels',
    name: 'Conversational interface',
    short: 'Voice and WhatsApp in one place.',
    status: 'testing',
    points: [
      'WhatsApp Business integration for incoming and outgoing messages',
      'Inbound voice calls with real-time speech-to-text and text-to-speech',
      'Natural turn-taking: detects pauses and lets callers interrupt',
      'Many conversations at once, each with its own session',
      'One conversation history per student across channels',
    ],
  },
  {
    icon: 'route',
    name: 'Agentic orchestration',
    short: 'Understands the request and sends it to the right place.',
    status: 'live',
    points: [
      'Detects what the student wants: information, personal data, exam help or a human',
      'Runs multi-step workflows across modules',
      'Checks every action against permissions before it runs',
      'Combines results into one clear reply',
      'Escalates to staff when it is not confident',
    ],
  },
  {
    icon: 'user',
    name: 'Student lifecycle',
    short: 'From first inquiry to enrolled student.',
    status: 'soon',
    points: [
      'Captures leads from first-time inquiries and follows up automatically',
      'Reads application documents with OCR and extracts the details',
      'Checks eligibility with a clear explanation',
      'Recommends programs that match the applicant',
      'Reminders for deadlines, missing documents and dues',
    ],
  },
  {
    icon: 'database',
    name: 'Self-improving knowledge base',
    short: 'Grounded answers that get better with staff approval.',
    status: 'live',
    points: [
      'Loads institute documents, websites and policies',
      'Hybrid search: meaning-based and keyword search together',
      'Confidence score for every answer',
      'Logs unanswered questions and groups them into themes',
      'Staff-approved answers are added to the knowledge base',
    ],
  },
  {
    icon: 'grad',
    name: 'AI exam preparation',
    short: 'A personal tutor for every enrolled course.',
    status: 'live',
    points: [
      'Separate knowledge store for each course',
      'Routes each question to the right course automatically',
      'Re-searches when the first results are weak',
      'Checks answers against the sources to remove made-up claims',
      'Practice questions, weak-topic tracking and study plans',
    ],
  },
  {
    icon: 'layout',
    name: 'Institute platform',
    short: 'Website, student portal and staff dashboard.',
    status: 'live',
    points: [
      'Student portal: dashboard, exam assistant, practice and study plan',
      'Staff dashboard with conversations, escalations and knowledge gaps',
      'Operational and exam-preparation reports',
      'Audit log viewer for administrators',
      'Report export to PDF and CSV (coming soon)',
    ],
  },
  {
    icon: 'shield',
    name: 'Privacy and security',
    short: 'Every action checked, every access recorded.',
    status: 'live',
    points: [
      'Three roles: administrator, staff and student',
      'Role-permission matrix, with staff limited to their department',
      'Identity check before any personal or fee data is shared',
      'Students only ever see their own data',
      'Tamper-evident audit log with an integrity check',
    ],
  },
  {
    icon: 'plug',
    name: 'Institute system integration',
    short: 'Works with the systems you already have.',
    status: 'live',
    points: [
      'Secure API connection to your student management system',
      'Keeps students and enrolments in sync',
      'Retries and falls back to cached data if your system is down',
      'Mapping layer that adapts to each institute\'s data format',
      'Log of every data exchange',
    ],
  },
  {
    icon: 'card',
    name: 'Payments and fees',
    short: 'Invoices, payments and reminders in the chat.',
    status: 'soon',
    points: [
      'Fee invoices from your fee structure',
      'Secure payment links, card details never stored',
      'Installments, partial payments and refunds',
      'Receipts sent on the student\'s channel',
      'Automatic reconciliation with flagged mismatches',
    ],
  },
]

export const STEPS = [
  {
    n: '01',
    title: 'Connect your institute',
    text: 'We connect EduGreet to your student management system with a secure API. Students sign in with the ID and password they already have.',
    detail: 'Students and enrolments sync automatically',
  },
  {
    n: '02',
    title: 'Load your knowledge',
    text: 'Your course notes, past papers, policies and website go into separate knowledge stores, one for each course plus one for general questions.',
    detail: 'Every document keeps its source',
  },
  {
    n: '03',
    title: 'Students ask, anywhere',
    text: 'On the portal, WhatsApp or a phone call, EduGreet works out what the student needs, checks they are allowed to see it, and answers with sources.',
    detail: 'Answers in seconds, at any hour',
  },
  {
    n: '04',
    title: 'Staff stay in control',
    text: 'Anything EduGreet cannot answer goes to the escalation queue or the knowledge-gap report. Staff answer it once and EduGreet learns it.',
    detail: 'Nothing is learned without approval',
  },
]

export function slug(s) {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '')
}
