import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../auth'

/* ---------- small building blocks for the public website ---------- */

export function Wordmark({ className = '' }) {
  return (
    <Link to="/" className={`flex items-center ${className}`} aria-label="EduGreet home">
      <span className="font-serif text-2xl leading-none tracking-tight text-cream">edugreet</span>
    </Link>
  )
}

export function Eyebrow({ children }) {
  return <div className="font-mono text-xs uppercase tracking-[0.18em] text-mint">{children}</div>
}

export function Heading({ as: Tag = 'h2', className = '', children }) {
  return <Tag className={`font-serif font-normal leading-[1.08] tracking-tight text-cream ${className}`}>{children}</Tag>
}

export function Section({ id, className = '', children }) {
  return (
    <section id={id} className={`mx-auto max-w-6xl scroll-mt-28 px-5 py-20 md:px-8 ${className}`}>
      {children}
    </section>
  )
}

export function PrimaryLink({ to, children, className = '' }) {
  return (
    <Link
      to={to}
      className={`inline-flex items-center gap-2 rounded-xl bg-cream px-5 py-3 text-sm font-medium text-ink-950 transition hover:bg-white ${className}`}
    >
      {children}
    </Link>
  )
}

export function GhostLink({ to, children, className = '' }) {
  return (
    <Link
      to={to}
      className={`inline-flex items-center gap-2 rounded-xl border border-white/15 px-5 py-3 text-sm font-medium text-cream transition hover:bg-white/5 ${className}`}
    >
      {children}
    </Link>
  )
}

export function StatusTag({ status }) {
  const map = {
    live: ['Live in pilot', 'bg-mint/15 text-mint ring-mint/30'],
    testing: ['In testing', 'bg-amber-300/10 text-amber-200 ring-amber-200/25'],
    soon: ['Coming soon', 'bg-white/5 text-sand ring-white/15'],
  }
  const [label, cls] = map[status] || map.soon
  return <span className={`inline-flex whitespace-nowrap rounded-full px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider ring-1 ring-inset ${cls}`}>{label}</span>
}

const ICONS = {
  chat: <><path d="M4 5h16v11H9l-5 4z" /><path d="M8 9h8M8 12h5" /></>,
  channels: <><rect x="3" y="4" width="8" height="7" rx="2" /><rect x="13" y="13" width="8" height="7" rx="2" /><path d="M7 11v4a2 2 0 0 0 2 2h4M17 13V9a2 2 0 0 0-2-2h-4" /></>,
  book: <><path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z" /><path d="M4 19V5M9 7h6" /></>,
  support: <><circle cx="12" cy="12" r="8" /><circle cx="12" cy="12" r="3" /><path d="m6.3 6.3 3.6 3.6M14.1 14.1l3.6 3.6M17.7 6.3l-3.6 3.6M9.9 14.1l-3.6 3.6" /></>,
  route: <><circle cx="6" cy="6" r="2.5" /><circle cx="18" cy="18" r="2.5" /><path d="M8.5 6H15a3 3 0 0 1 0 6H9a3 3 0 0 0 0 6h6.5" /></>,
  user: <><circle cx="12" cy="8" r="3.5" /><path d="M5 20a7 7 0 0 1 14 0" /></>,
  database: <><ellipse cx="12" cy="6" rx="7" ry="3" /><path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6" /></>,
  grad: <><path d="m2 9 10-5 10 5-10 5z" /><path d="M6 11v5c3 2 9 2 12 0v-5" /></>,
  layout: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M3 9h18M9 9v11" /></>,
  shield: <><path d="M12 3 5 6v6c0 4 3 7.5 7 9 4-1.5 7-5 7-9V6z" /><path d="m9 12 2 2 4-4" /></>,
  plug: <><path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4" /></>,
  card: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 10h18M7 15h4" /></>,
  spark: <><path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M18 6l-2.5 2.5M8.5 15.5 6 18" /></>,
  check: <path d="m5 12 4 4 10-10" />,
  arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
  panel: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M9 4v16" /></>,
  logout: <><path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3" /><path d="M10 17l-5-5 5-5M5 12h11" /></>,
}

export function Icon({ name, className = 'h-5 w-5' }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ICONS[name]}
    </svg>
  )
}

/* The conversation card shown in the hero (like a product screenshot, drawn in HTML). */
export function ChatCard() {
  return (
    <div className="glass w-full max-w-md overflow-hidden text-sm">
      <div className="flex items-center justify-between border-b border-white/10 px-4 py-2.5">
        <div className="flex items-center gap-2 font-mono text-xs text-sand">
          <span className="h-2 w-2 rounded-full bg-mint" /> student chat · exam assistant
        </div>
        <span className="font-mono text-[10px] text-dust">24/7</span>
      </div>
      <div className="space-y-3 p-4">
        <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-mint/90 px-3.5 py-2 text-ink-950">
          A machine costs 100k. Fair value less costs to sell is 70k, value in use is 85k. Is it impaired?
        </div>
        <div className="w-fit max-w-[92%] rounded-2xl rounded-bl-md bg-white/[0.06] px-3.5 py-2.5 text-cream/90">
          <p>Yes. Recoverable amount is the <b className="text-cream">higher</b> of the two: 85k.</p>
          <p className="mt-1.5 font-mono text-[12px] text-sand">100k − 85k = <span className="text-mint">15k impairment loss</span> [1]</p>
          <div className="mt-2.5 flex flex-wrap gap-1.5 font-mono text-[10px]">
            <span className="rounded-md bg-white/5 px-1.5 py-0.5 text-sand">[1] Course notes · Impairment</span>
            <span className="rounded-md bg-mint/15 px-1.5 py-0.5 text-mint">confidence: high</span>
          </div>
        </div>
        <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-mint/90 px-3.5 py-2 text-ink-950">
          Give me 3 practice questions on this.
        </div>
        <div className="flex items-center gap-1.5 px-1 text-dust">
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-sand" />
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-sand [animation-delay:150ms]" />
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-sand [animation-delay:300ms]" />
        </div>
      </div>
    </div>
  )
}

/* Partner logo strip. Only real partners go here. */
export function PartnerStrip() {
  return (
    <div className="mx-auto max-w-6xl px-5 py-12 text-center md:px-8">
      <p className="font-serif text-xl text-cream md:text-2xl">
        Trusted partners <span className="text-dust">who count on EduGreet for their students.</span>
      </p>
      <div className="mt-8 flex flex-wrap items-center justify-center gap-4">
        <Link
          to="/partners"
          className="group flex items-center gap-3 rounded-2xl border border-white/10 bg-white/[0.03] px-5 py-3 transition hover:border-mint/40"
        >
          <span className="grid h-10 w-10 place-items-center rounded-xl bg-cream font-serif text-lg font-medium text-ink-950">IQ</span>
          <span className="text-left">
            <span className="block text-sm font-medium text-cream">IQ School of Finance</span>
            <span className="block font-mono text-[11px] text-dust">Chartered Accountancy · Pakistan</span>
          </span>
          <span className="ml-2 rounded-full bg-mint/15 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-mint">pilot partner</span>
        </Link>
        <div className="rounded-2xl border border-dashed border-white/10 px-5 py-4 font-mono text-xs text-dust">
          your institute next
        </div>
      </div>
    </div>
  )
}

/* ---------- FAQs (about EduGreet, not about any one institute) ---------- */

export const FAQS = [
  {
    q: 'What is EduGreet?',
    a: 'EduGreet is an AI platform that helps education institutes look after their students and applicants. It answers questions around the clock, helps students prepare for exams, and passes anything it cannot handle to the right staff member.',
  },
  {
    q: 'Which institutes can use it?',
    a: 'Any education institute: academies, colleges, universities and professional training schools. Each institute gets its own knowledge base, branding, staff accounts and data. Our first pilot partner is IQ School of Finance, a Chartered Accountancy institute.',
  },
  {
    q: 'Where do the answers come from?',
    a: 'Only from material the institute has approved: course notes, past papers, policies and website information. Every answer shows its sources, and a second check removes anything the sources do not support.',
  },
  {
    q: 'What happens when EduGreet does not know the answer?',
    a: 'It says so instead of guessing, saves the question as a knowledge gap and offers a human. Staff see the gaps grouped by theme, write the answer once and approve it, and EduGreet uses it from then on.',
  },
  {
    q: 'Which channels does it work on?',
    a: 'The student portal on the web today, with WhatsApp in testing and voice calls on the roadmap. One conversation history follows the student across channels.',
  },
  {
    q: 'Do we have to replace our current systems?',
    a: 'No. EduGreet connects to the student management system you already use through a secure API, keeps student and enrolment data in sync, and carries on with cached data if that system is briefly down.',
  },
  {
    q: 'How is student data protected?',
    a: 'Access is role based (administrator, staff, student), students only see their own data, identity is checked before any personal or fee information is shared, and every action is recorded in a tamper-evident audit log.',
  },
  {
    q: 'How do we get started?',
    a: 'We start with a pilot: you share your course material and a test connection to your student system, we set up your knowledge base and portals, and your staff review the answers before students use it.',
  },
]

export function FaqSection({ id = 'faq', className = '' }) {
  const [open, setOpen] = useState(0)
  return (
    <Section id={id} className={className}>
      <div className="grid gap-10 md:grid-cols-[1fr_2fr]">
        <div>
          <Heading as="h1" className="text-5xl md:text-6xl">Questions</Heading>
          <p className="mt-4 max-w-xs text-sm text-sand">About EduGreet for institutes, staff and students.</p>
        </div>
        <div className="divide-y divide-white/10 border-y border-white/10">
          {FAQS.map((f, i) => (
            <div key={f.q}>
              <button
                type="button"
                onClick={() => setOpen(open === i ? -1 : i)}
                aria-expanded={open === i}
                className="flex w-full items-center justify-between gap-6 py-5 text-left"
              >
                <span className="font-serif text-xl text-cream">{f.q}</span>
                <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-full border border-white/15 text-sand transition ${open === i ? 'rotate-45' : ''}`}>+</span>
              </button>
              {open === i && <p className="-mt-1 pb-6 pr-10 text-[15px] leading-relaxed text-sand">{f.a}</p>}
            </div>
          ))}
        </div>
      </div>
    </Section>
  )
}

export function CtaBand() {
  return (
    <Section>
      <div className="paint overflow-hidden rounded-3xl border border-white/10 px-8 py-16 md:px-14">
        <Heading className="max-w-2xl text-4xl md:text-5xl">Give every student an answer, any time they ask.</Heading>
        <p className="mt-4 max-w-xl text-sand">See EduGreet working with a real institute's courses, or sign in to your portal.</p>
        <div className="mt-8 flex flex-wrap gap-3">
          <PrimaryLink to="/how-it-works">See how it works <Icon name="arrow" className="h-4 w-4" /></PrimaryLink>
          <GhostLink to="/login">Sign in</GhostLink>
        </div>
      </div>
    </Section>
  )
}

/* ---------- layout ---------- */

const NAV = [
  { to: '/', label: 'Home', end: true },
  { to: '/features', label: 'Features' },
  { to: '/how-it-works', label: 'How it works' },
  { to: '/partners', label: 'Partners' },
  { to: '/faqs', label: 'FAQs' },
]

export function PublicLayout() {
  const { user } = useAuth()
  const { pathname, hash } = useLocation()
  const [menu, setMenu] = useState(false)
  const portal = user ? (user.role === 'student' ? '/student' : '/staff') : null

  useEffect(() => {
    setMenu(false)
    if (!hash) {
      window.scrollTo(0, 0)
      return
    }
    // wait for the page (and fonts) to lay out before jumping to the section
    const t = setTimeout(() => document.getElementById(hash.slice(1))?.scrollIntoView({ behavior: 'smooth' }), 120)
    return () => clearTimeout(t)
  }, [pathname, hash])

  // dark page background behind the public site (the portals stay light)
  useEffect(() => {
    document.documentElement.style.background = '#17120e'
    return () => {
      document.documentElement.style.background = ''
    }
  }, [])

  const link = ({ isActive }) =>
    `rounded-lg px-3 py-1.5 text-sm transition ${isActive ? 'bg-white/10 text-cream' : 'text-sand hover:text-cream'}`

  return (
    <div className="site">
      <header className="sticky top-3 z-30 px-3 md:top-4">
        <div className="mx-auto flex max-w-4xl items-center justify-between gap-4 rounded-2xl border border-white/10 bg-ink-900/80 px-4 py-2 shadow-xl backdrop-blur-md">
          <Wordmark />
          <nav className="hidden items-center gap-1 md:flex">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to} end={n.end} className={link}>{n.label}</NavLink>
            ))}
          </nav>
          <div className="flex items-center gap-2">
            <Link
              to={portal || '/login'}
              className="rounded-xl border border-white/15 bg-white/5 px-4 py-1.5 text-sm font-medium text-cream transition hover:bg-white/10"
            >
              {portal ? 'Open portal' : 'Sign in'}
            </Link>
            <button
              type="button"
              onClick={() => setMenu(!menu)}
              className="grid h-8 w-8 place-items-center rounded-lg text-sand md:hidden"
              aria-label="Menu"
              aria-expanded={menu}
            >
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
                <path d={menu ? 'M6 6l12 12M18 6 6 18' : 'M4 7h16M4 12h16M4 17h16'} />
              </svg>
            </button>
          </div>
        </div>
        {menu && (
          <nav className="mx-auto mt-2 flex max-w-4xl flex-col rounded-2xl border border-white/10 bg-ink-900/95 p-2 backdrop-blur-md md:hidden">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to} end={n.end} className={link}>{n.label}</NavLink>
            ))}
          </nav>
        )}
      </header>

      <main>
        <Outlet />
      </main>

      <footer className="border-t border-white/10">
        <div className="mx-auto grid max-w-6xl gap-10 px-5 py-14 md:grid-cols-[2fr_1fr_1fr] md:px-8">
          <div>
            <Wordmark />
            <p className="mt-4 max-w-sm text-sm text-sand">
              The AI student engagement platform for education institutes. Answers, exam preparation and student
              support on every channel.
            </p>
          </div>
          <div className="text-sm">
            <div className="font-mono text-xs uppercase tracking-wider text-dust">Product</div>
            <ul className="mt-3 space-y-2 text-sand">
              <li><Link to="/features" className="hover:text-cream">Features</Link></li>
              <li><Link to="/how-it-works" className="hover:text-cream">How it works</Link></li>
              <li><Link to="/partners" className="hover:text-cream">Partners</Link></li>
              <li><Link to="/faqs" className="hover:text-cream">FAQs</Link></li>
            </ul>
          </div>
          <div className="text-sm">
            <div className="font-mono text-xs uppercase tracking-wider text-dust">Portals</div>
            <ul className="mt-3 space-y-2 text-sand">
              <li><Link to="/login" className="hover:text-cream">Student sign in</Link></li>
              <li><Link to="/login?as=staff" className="hover:text-cream">Staff sign in</Link></li>
            </ul>
          </div>
        </div>
        <div className="border-t border-white/5">
          <div className="mx-auto max-w-6xl px-5 py-5 font-mono text-[11px] text-dust md:px-8">
            © 2026 EduGreet · Final Year Project, COMSATS University Islamabad
          </div>
        </div>
      </footer>
    </div>
  )
}
