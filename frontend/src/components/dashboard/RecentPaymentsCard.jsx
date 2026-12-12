import { ArrowRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Avatar } from '../Avatar'

/**
 * Card listing recent circle payments with a link to the full payments view.
 */
export function RecentPaymentsCard({ payments }) {
  return (
    <div className="rounded-[18px] bg-white p-5 shadow-[0_2px_10px_rgba(59,32,15,0.03)] sm:p-6">
      <ul className="space-y-5">
        {payments.map((payment) => (
          <li key={payment.id} className="flex items-start justify-between gap-4">
            <div className="flex items-start gap-3.5">
              <Avatar src={payment.payer?.avatar ?? payment.avatar} name={payment.payer?.name} sizeClass="h-9 w-9" />
              <div>
                <p className="text-[13px] font-semibold text-espresso">{payment.title}</p>
                <p className="mt-0.5 text-[12px] text-muted">{payment.group}</p>
                <p className="mt-0.5 text-[11px] text-muted">{payment.date}</p>
              </div>
            </div>
            <p className="shrink-0 text-[14px] font-semibold text-espresso">{payment.amount}</p>
          </li>
        ))}
      </ul>

      <div className="mt-6 pt-1">
        <Link
          to="/payments"
          className="auth-link inline-flex items-center gap-1.5 text-[12px] font-semibold transition-colors hover:underline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-coffee"
        >
          <span>View all payments</span>
          <ArrowRight size={13} strokeWidth={2} aria-hidden="true" />
        </Link>
      </div>
    </div>
  )
}
