import { CtaBand, Eyebrow, Heading, Icon, Section, StatusTag } from '../../components/site'
import { CAPABILITIES, MODULES, slug } from './content'

export default function Features() {
  return (
    <>
      <Section className="pb-10 pt-24">
        <Eyebrow>Features</Eyebrow>
        <Heading as="h1" className="mt-4 max-w-3xl text-5xl md:text-6xl">
          Everything an institute needs to support students at scale.
        </Heading>
        <p className="mt-5 max-w-2xl text-lg text-sand">
          EduGreet is built from nine modules that work together: channels, an agent that decides what to do,
          a knowledge base, an exam tutor, and the security and integrations that keep it all safe.
        </p>
        <div className="mt-8 flex flex-wrap gap-4 font-mono text-xs text-dust">
          <span className="flex items-center gap-2"><StatusTag status="live" /> working today</span>
          <span className="flex items-center gap-2"><StatusTag status="testing" /> built, being tested</span>
          <span className="flex items-center gap-2"><StatusTag status="soon" /> on the roadmap</span>
        </div>
      </Section>

      {/* Capabilities summary */}
      <Section className="py-6">
        <div className="grid gap-px overflow-hidden rounded-3xl border border-white/10 bg-white/10 md:grid-cols-4">
          {CAPABILITIES.map((c) => (
            <div key={c.title} className="bg-ink-900 p-6">
              <Icon name={c.icon} className="h-6 w-6 text-mint" />
              <div className="mt-4 font-serif text-xl leading-snug text-cream">{c.title}</div>
            </div>
          ))}
        </div>
      </Section>

      {/* Modules */}
      <Section className="pt-10">
        <div className="divide-y divide-white/10 border-y border-white/10">
          {MODULES.map((m, i) => (
            <div id={slug(m.name)} key={m.name} className="grid scroll-mt-28 gap-6 py-10 md:grid-cols-[1fr_1.3fr]">
              <div>
                <div className="flex items-center gap-3">
                  <span className="font-mono text-sm text-dust">{String(i + 1).padStart(2, '0')}</span>
                  <StatusTag status={m.status} />
                </div>
                <div className="mt-4 flex items-center gap-3">
                  <span className="grid h-10 w-10 place-items-center rounded-xl bg-mint/10 text-mint">
                    <Icon name={m.icon} className="h-5 w-5" />
                  </span>
                  <Heading as="h2" className="text-3xl">{m.name}</Heading>
                </div>
                <p className="mt-3 text-sand">{m.short}</p>
              </div>
              <ul className="grid gap-3 sm:grid-cols-2">
                {m.points.map((p) => (
                  <li key={p} className="flex items-start gap-2.5 rounded-2xl border border-white/10 bg-ink-900/50 p-4 text-sm text-cream/90">
                    <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-mint" />
                    {p}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Section>

      <CtaBand />
    </>
  )
}
