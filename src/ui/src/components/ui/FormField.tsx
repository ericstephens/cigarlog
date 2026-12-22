import { useId } from "react"

interface FormFieldProps {
  label: string
  error?: string
  children: React.ReactNode
  htmlFor?: string
}

export function FormField({ label, error, children, htmlFor }: FormFieldProps) {
  const generatedId = useId()
  const id = htmlFor ?? generatedId

  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium text-zinc-300">
        {label}
      </label>
      <div id={id}>
        {children}
      </div>
      {error && <p id={`${id}-error`} className="text-xs text-red-400" role="alert">{error}</p>}
    </div>
  )
}
