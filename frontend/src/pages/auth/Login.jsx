import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Mail, Lock } from 'lucide-react'
import { useAuth } from '../../context/useAuth'
import { formatApiError } from '../../services/api'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/forms/FormFields'
import { AuthLayout } from '../../components/auth/BrandArtwork'
import { Alert } from '../../components/ui/Alert'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export function Login() {
  const navigate = useNavigate()
  const { customerLogin } = useAuth()
  const [formData, setFormData] = useState({ email: '', password: '' })
  const [errors, setErrors] = useState({})
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const validate = () => {
    const newErrors = {}
    if (!formData.email) newErrors.email = 'Email is required'
    else if (!EMAIL_PATTERN.test(formData.email)) newErrors.email = 'Invalid email format'
    if (!formData.password) newErrors.password = 'Password is required'
    setErrors(newErrors)
    return Object.keys(newErrors).length === 0
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    if (!validate()) return

    setLoading(true)
    setError('')
    try {
      const result = await customerLogin({ email: formData.email.trim(), password: formData.password })
      if (result.success) navigate('/dashboard')
      else setError(result.error)
    } catch (err) {
      setError(formatApiError(err, 'Login failed. Check your email and password and try again.'))
    } finally {
      setLoading(false)
    }
  }

  const handleChange = (event) => {
    const { name, value } = event.target
    setFormData((previous) => ({ ...previous, [name]: value }))
    if (errors[name]) setErrors((previous) => ({ ...previous, [name]: '' }))
  }

  return (
    <AuthLayout mode="login">
      <div className="w-full max-w-md space-y-7 rounded-3xl border border-slate-200 bg-white p-6 shadow-xl shadow-slate-900/5 sm:p-9">
        <div className="text-center">
          <Link to="/" className="mb-8 inline-flex items-center gap-3">
            <img src="/insurex-nexus-ai-logo.jpg" alt="InsureX Nexus AI logo" className="h-12 w-12 rounded-xl object-cover" />
            <span className="text-2xl font-bold text-gray-900">InsureX Nexus AI</span>
          </Link>
          <h1 className="text-3xl font-bold text-gray-900">Customer sign in</h1>
          <p className="mt-2 text-gray-600">Sign in with your email and password</p>
        </div>

        <form className="mt-8 space-y-6" onSubmit={handleSubmit} noValidate>
          {error && <Alert>{error}</Alert>}

          <div className="space-y-4">
            <Input
              label="Email address"
              type="email"
              name="email"
              value={formData.email}
              onChange={handleChange}
              error={errors.email}
              placeholder="you@example.com"
              autoComplete="email"
              required
              leftIcon={<Mail className="h-5 w-5 text-gray-400" />}
            />

            <Input
              label="Password"
              type="password"
              name="password"
              value={formData.password}
              onChange={handleChange}
              error={errors.password}
              autoComplete="current-password"
              required
              leftIcon={<Lock className="h-5 w-5 text-gray-400" />}
            />
          </div>

          <Button type="submit" fullWidth loading={loading} className="py-3">
            Sign in
          </Button>

          <Button type="button" variant="outline" fullWidth className="py-3" onClick={() => navigate('/staff-login')}>
            Staff login
          </Button>
        </form>

        <div className="text-center">
          <p className="text-sm text-gray-600">
            Don&apos;t have an account?{' '}
            <Link to="/register" className="font-medium text-primary hover:underline">
              Sign up
            </Link>
          </p>
        </div>
      </div>
    </AuthLayout>
  )
}

export default Login
