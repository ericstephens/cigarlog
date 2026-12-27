type EmptyToNull<T> = { [K in keyof T]: Exclude<T[K], ''> | null }

// An empty input means "no value". Send null, not undefined: JSON leaves
// undefined keys out, and a PATCH keeps the old value of a missing key.
export function emptyToNull<T extends object>(data: T): EmptyToNull<T> {
  return Object.fromEntries(
    Object.entries(data).map(([k, v]) => [k, v === '' ? null : v]),
  ) as EmptyToNull<T>
}

export interface Option {
  value: string
  label: string
}

// A <select> whose value has no matching option falls back to its empty option,
// and a save then clears the field. Keep the record's current value selectable
// while the options load, or when the list no longer holds it. Key the options
// by value so React keeps the selected element when the full list arrives.
export function withCurrent(options: Option[], current: string | null | undefined): Option[] {
  if (!current || options.some((o) => o.value === current)) return options
  return [{ value: current, label: '(current selection)' }, ...options]
}
