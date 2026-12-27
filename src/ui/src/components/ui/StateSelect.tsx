import { forwardRef } from 'react'
import { withCurrent } from '../../utils/forms'

const US_STATES = [
  ['AL', 'Alabama'], ['AK', 'Alaska'], ['AZ', 'Arizona'], ['AR', 'Arkansas'],
  ['CA', 'California'], ['CO', 'Colorado'], ['CT', 'Connecticut'], ['DE', 'Delaware'],
  ['FL', 'Florida'], ['GA', 'Georgia'], ['HI', 'Hawaii'], ['ID', 'Idaho'],
  ['IL', 'Illinois'], ['IN', 'Indiana'], ['IA', 'Iowa'], ['KS', 'Kansas'],
  ['KY', 'Kentucky'], ['LA', 'Louisiana'], ['ME', 'Maine'], ['MD', 'Maryland'],
  ['MA', 'Massachusetts'], ['MI', 'Michigan'], ['MN', 'Minnesota'], ['MS', 'Mississippi'],
  ['MO', 'Missouri'], ['MT', 'Montana'], ['NE', 'Nebraska'], ['NV', 'Nevada'],
  ['NH', 'New Hampshire'], ['NJ', 'New Jersey'], ['NM', 'New Mexico'], ['NY', 'New York'],
  ['NC', 'North Carolina'], ['ND', 'North Dakota'], ['OH', 'Ohio'], ['OK', 'Oklahoma'],
  ['OR', 'Oregon'], ['PA', 'Pennsylvania'], ['RI', 'Rhode Island'], ['SC', 'South Carolina'],
  ['SD', 'South Dakota'], ['TN', 'Tennessee'], ['TX', 'Texas'], ['UT', 'Utah'],
  ['VT', 'Vermont'], ['VA', 'Virginia'], ['WA', 'Washington'], ['WV', 'West Virginia'],
  ['WI', 'Wisconsin'], ['WY', 'Wyoming'], ['DC', 'District of Columbia'],
] as const

interface StateSelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  /** The record's saved state, kept selectable when it is not a listed code. */
  current?: string | null
}

export const StateSelect = forwardRef<HTMLSelectElement, StateSelectProps>(
  ({ className, current, ...props }, ref) => (
    <select
      ref={ref}
      className={
        'w-full rounded-md border border-zinc-700 bg-zinc-800 px-3 py-2 text-sm text-white ' +
        'placeholder-zinc-500 focus:outline-none focus:ring-2 focus:ring-amber-600 ' +
        (className ?? '')
      }
      {...props}
    >
      <option value="">— select state —</option>
      {withCurrent(US_STATES.map(([abbr, name]) => ({ value: abbr, label: `${abbr} – ${name}` })), current).map((o) => (
        <option key={o.value} value={o.value}>{o.label}</option>
      ))}
    </select>
  ),
)
StateSelect.displayName = 'StateSelect'
