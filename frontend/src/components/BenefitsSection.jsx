const benefits = [
  {
    number: '01 / Your people',
    title: 'One place for every circle',
    description: 'Office chai crew or weekend foodies—keep each group and its turns separate.',
  },
  {
    number: '02 / Shared clarity',
    title: 'A history you can trust',
    description: 'Know who treated, what was spent, and when. No scrolling through old chats.',
  },
  {
    number: '03 / More ease',
    title: 'Fair turns, fewer reminders',
    description: 'See the next payer at a glance and leave the awkward “your turn” talk behind.',
  },
]

export function BenefitsSection() {
  return (
    <section className="site-shell section-light" id="why-foody">
      <h2 className="max-w-[760px] font-display text-[42px] leading-[1.02] tracking-[-0.06em] text-espresso sm:text-[55px]">
        Everything your circle needs.
        <br />
        Nothing that gets in the way.
      </h2>
      <div className="mt-12 grid gap-9 md:grid-cols-3 md:gap-7 lg:mt-16">
        {benefits.map((benefit) => (
          <article key={benefit.number}>
            <p className="text-[10px] font-bold uppercase text-coffee">{benefit.number}</p>
            <h3 className="mt-6 font-display text-[25px] leading-[1.06] tracking-[-0.04em] text-espresso">{benefit.title}</h3>
            <p className="mt-5 text-[14px] leading-[1.55] text-muted">{benefit.description}</p>
          </article>
        ))}
      </div>
    </section>
  )
}
