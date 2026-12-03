import { createFileRoute, redirect } from '@tanstack/react-router'

// Applications come from the WordPress careers form (see ../client-demo). This app is only the HR dashboard.
export const Route = createFileRoute('/')({
  beforeLoad: () => {
    throw redirect({ to: '/dashboard' })
  },
})
