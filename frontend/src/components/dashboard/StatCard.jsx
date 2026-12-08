/**
 * Summary metric card for the Foody dashboard.
 * Subtitle is shown on sm+ screens to match the compact mobile layout.
 */
export function StatCard({ label, value, subtitle }) {
  return (
    <article className="flex flex-col justify-between rounded-[16px] bg-white p-3.5 shadow-[0_2px_10px_rgba(59,32,15,0.03)] sm:p-6">
      <p className="text-[10.5px] font-medium leading-[1.25] tracking-[-0.01em] text-muted sm:text-[12px] sm:tracking-normal">
        {label}
      </p>
      <div className="mt-2.5 sm:mt-3">
        <p className="font-display text-[28px] leading-none tracking-[-0.04em] text-espresso sm:text-[34px]">
          {value}
        </p>
        {subtitle && (
          <p className="mt-2.5 hidden text-[12px] leading-[1.35] text-muted sm:block">{subtitle}</p>
        )}
      </div>
    </article>
  )
}
