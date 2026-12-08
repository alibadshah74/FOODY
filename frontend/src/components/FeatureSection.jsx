export function FeatureSection() {
  return (
    <section className="bg-dark-coffee text-cream">
      <div className="site-shell grid items-center gap-12 py-16 sm:py-20 lg:grid-cols-[0.88fr_1.12fr] lg:gap-20 lg:py-[100px]">
        <div className="max-w-[560px]">
          <p className="eyebrow eyebrow-light">Friendship first. Fairness always.</p>
          <h2 className="mt-7 font-display text-[46px] leading-[0.98] tracking-[-0.06em] sm:text-[58px]">
            Your next treat,
            <br />
            without the debate.
          </h2>
          <p className="mt-7 max-w-[560px] text-[16px] leading-[1.55] text-cream/80 sm:text-[17px]">
            No more guessing who paid last. A clear rotation and a shared history make every outing feel easy.
          </p>
          <p className="mt-7 text-[14px] font-medium text-cream/90">Less mental math. More meaningful moments.</p>
        </div>

        <div className="rounded-[17px] bg-cream p-6 text-espresso shadow-[0_12px_30px_rgba(0,0,0,0.08)] sm:p-8">
          <div className="flex items-start justify-between gap-4">
            <h3 className="font-display text-[29px] leading-none tracking-[-0.04em] sm:text-[32px]">The Chai Circle</h3>
            <span className="pt-1 text-[11px] text-muted">4 friends</span>
          </div>
          <div className="mt-7 rounded-[11px] bg-soft-beige px-5 py-5">
            <p className="text-[9px] font-bold uppercase text-muted">Next turn</p>
            <p className="mt-2 font-display text-[24px] leading-none tracking-[-0.035em]">Aarav&apos;s got this one.</p>
            <p className="mt-2 text-[12px] text-muted">A fair turn for every friend.</p>
          </div>
          <p className="mt-7 text-[10px] font-bold uppercase text-muted">Recent treats</p>
          <div className="mt-5 space-y-5">
            <div className="flex items-start justify-between gap-5 text-[13px]">
              <div>
                <p className="font-semibold">Meera</p>
                <p className="mt-1 text-[12px] text-muted">Yesterday · Evening chai</p>
              </div>
              <p className="font-semibold">₹240</p>
            </div>
            <div className="flex items-start justify-between gap-5 text-[13px]">
              <div>
                <p className="font-semibold">Kabir</p>
                <p className="mt-1 text-[12px] text-muted">18 Feb · Snack break</p>
              </div>
              <p className="font-semibold">₹360</p>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
