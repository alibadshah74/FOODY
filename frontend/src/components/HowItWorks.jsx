const steps = [
  {
    number: '01',
    title: 'Bring your circle together',
    description: 'Create a group and invite the friends you share your favourite food moments with.',
  },
  {
    number: '02',
    title: 'Take turns, not the stress',
    description: 'See who’s up next. Let one friend treat the group, then pass the turn along.',
  },
  {
    number: '03',
    title: 'Keep the memories fair',
    description: 'Log who paid and when. Your shared history keeps everyone on the same page.',
  },
]

export function HowItWorks() {
  return (
    <section className="site-shell section-light" id="how-it-works">
      <div className="max-w-[650px]">
        <h2 className="section-title">A little less “who&apos;s paying?”</h2>
        <p className="section-lead">Three simple steps. More time for the people at your table.</p>
      </div>
      <div className="mt-10 grid gap-4 md:grid-cols-3 lg:mt-12 lg:gap-5">
        {steps.map((step) => (
          <article className="rounded-[16px] bg-white p-7 sm:p-8" key={step.number}>
            <p className="font-display text-[25px] leading-none text-caramel">{step.number}</p>
            <h3 className="mt-6 font-display text-[25px] leading-[1.08] tracking-[-0.04em] text-espresso sm:text-[26px]">{step.title}</h3>
            <p className="mt-5 text-[14px] leading-[1.55] text-muted">{step.description}</p>
          </article>
        ))}
      </div>
    </section>
  )
}
