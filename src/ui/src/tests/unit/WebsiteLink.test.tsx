import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { WebsiteLink } from '../../components/WebsiteLink'

describe('WebsiteLink', () => {
  it('links an http(s) website', () => {
    render(<WebsiteLink website="https://example.com/" />)
    expect(screen.getByRole('link', { name: 'example.com/' })).toHaveAttribute('href', 'https://example.com/')
  })

  it.each(['example.com', 'javascript:alert(1)'])('shows %s as text, not a link', (website) => {
    render(<WebsiteLink website={website} />)
    expect(screen.getByText(website)).toBeInTheDocument()
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
  })

  it('shows a dash when there is no website', () => {
    render(<WebsiteLink website={null} />)
    expect(screen.getByText('—')).toBeInTheDocument()
  })
})
