import { Link } from 'react-router-dom'

export function NotFoundPage() {
  return (
    <main className="flex min-h-screen items-center justify-center px-6 text-center">
      <div>
        <h1 className="text-4xl font-bold text-slate-900">Page not found</h1>
        <Link className="mt-4 inline-block text-orange-600 underline" to="/">
          Return home
        </Link>
      </div>
    </main>
  )
}
