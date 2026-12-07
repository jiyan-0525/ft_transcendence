import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import MarkdownPreview from './MarkdownPreview'

it('renders raw HTML as text instead of creating HTML elements', () => {
  const { container } = render(
    <MarkdownPreview source={'<img src="x" onerror="doThing()">'} />,
  )

  expect(container.querySelector('img')).not.toBeInTheDocument()
  expect(screen.getByText('<img src="x" onerror="doThing()">')).toBeInTheDocument()
})

it('does not create links with unsafe protocols', () => {
  render(<MarkdownPreview source="[unsafe](javascript:doThing)" />)

  expect(screen.queryByRole('link', { name: 'unsafe' })).not.toBeInTheDocument()
  expect(screen.getByText('unsafe')).toBeInTheDocument()
})
