import { beforeEach, describe, expect, it } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { routes } from '@/appRoutes'
import { resetMockAuth } from '@/lib/mock/auth'
import { resetMockMarketplace } from '@/lib/mock/marketplace'
import { useAuthStore } from '@/stores/auth'
import type { User } from '@/types/models'

const alice: User = {
  id: 1,
  email: 'alice@example.com',
  username: 'alice',
  role: 'USER',
  isActive: true,
  createdAt: new Date('2026-12-01T00:00:00.000Z'),
}

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(<RouterProvider router={router} />)
  return router
}

beforeEach(() => {
  resetMockAuth()
  resetMockMarketplace()
  useAuthStore.setState({ status: 'authenticated', user: alice })
})

describe('Marketplace pages', () => {
  it('lists, filters, sorts, and scopes listings to My listings', async () => {
    const user = userEvent.setup()
    renderAt('/marketplace')

    expect(
      await screen.findByText('Keychron K2 Mechanical Keyboard'),
    ).toBeInTheDocument()
    expect(
      screen.getByText('The C Programming Language (2nd Edition)'),
    ).toBeInTheDocument()
    expect(screen.getByText('IKEA Adjustable Desk Lamp')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Category'), 'books')
    await waitFor(() => {
      expect(
        screen.queryByText('Keychron K2 Mechanical Keyboard'),
      ).not.toBeInTheDocument()
    })
    expect(
      screen.getByText('The C Programming Language (2nd Edition)'),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Reset' }))
    expect(
      await screen.findByText('Keychron K2 Mechanical Keyboard'),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: 'My listings' }))
    await waitFor(() => {
      expect(
        screen.queryByText('Keychron K2 Mechanical Keyboard'),
      ).not.toBeInTheDocument()
    })
    expect(
      screen.getByText('The C Programming Language (2nd Edition)'),
    ).toBeInTheDocument()
  })

  it('validates min/max price filter on submit', async () => {
    const user = userEvent.setup()
    renderAt('/marketplace')
    await screen.findByText('Keychron K2 Mechanical Keyboard')

    await user.type(screen.getByLabelText('Min price'), '100')
    await user.type(screen.getByLabelText('Max price'), '20')
    await user.click(screen.getByRole('button', { name: 'Apply' }))

    expect(
      await screen.findByText('Minimum price cannot exceed maximum price.'),
    ).toBeInTheDocument()
  })

  it('validates and creates a new listing with an image, then marks it sold and deletes it', async () => {
    const user = userEvent.setup()
    renderAt('/marketplace/new')

    expect(
      await screen.findByRole('heading', { name: /create a listing/i }),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Publish listing' }))
    expect(
      await screen.findByText('Enter a title for your listing.'),
    ).toBeInTheDocument()
    expect(
      screen.getByText('Add a short description of the item.'),
    ).toBeInTheDocument()

    await user.type(screen.getByLabelText('Title'), 'Monitor Stand')
    await user.type(
      screen.getByLabelText('Description'),
      'Solid aluminum stand in great condition.',
    )
    await user.type(screen.getByLabelText('Price'), '35.50')
    await user.type(
      screen.getByLabelText('Pickup location (optional)'),
      'Heilbronn Campus',
    )

    const file = new File(['fake-png'], 'stand.png', { type: 'image/png' })
    const fileInput = screen.getByLabelText(/photos/i)
    await user.upload(fileInput, file)
    expect(await screen.findByAltText('Listing photo 1')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Publish listing' }))

    expect(
      await screen.findByRole('heading', { name: 'Monitor Stand' }),
    ).toBeInTheDocument()
    expect(screen.getByText('€35.50')).toBeInTheDocument()
    expect(screen.getByText('Heilbronn Campus')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Sold' }))
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Sold' })).toBeDisabled()
    })

    await user.click(screen.getByRole('button', { name: 'Delete' }))
    expect(
      await screen.findByRole('dialog', { name: /delete listing/i }),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Delete listing' }))

    expect(
      await screen.findByRole('heading', {
        name: /buy and sell second-hand gear locally/i,
      }),
    ).toBeInTheDocument()
    expect(screen.queryByText('Monitor Stand')).not.toBeInTheDocument()
  })

  it('allows seller to edit own listing and blocks non-owner edit', async () => {
    const user = userEvent.setup()
    renderAt('/marketplace/2/edit')

    const titleInput = await screen.findByLabelText('Title')
    expect(titleInput).toHaveValue('The C Programming Language (2nd Edition)')
    await user.clear(titleInput)
    await user.type(titleInput, 'K&R C Book (Updated)')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(
      await screen.findByRole('heading', { name: 'K&R C Book (Updated)' }),
    ).toBeInTheDocument()
  })

  it('blocks editing another user listing', async () => {
    renderAt('/marketplace/1/edit')
    expect(
      await screen.findByText('Only the seller can edit this listing.'),
    ).toBeInTheDocument()
  })

  it('disables contact button on sold listing owned by another user', async () => {
    renderAt('/marketplace/3')
    expect(
      await screen.findByRole('heading', { name: 'IKEA Adjustable Desk Lamp' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Item sold' })).toBeDisabled()
  })

  it('restores category, status and sort filters from URL query parameters', async () => {
    const router = renderAt('/marketplace?category=electronics&status=AVAILABLE&sort=price_asc')

    expect(
      await screen.findByText('Keychron K2 Mechanical Keyboard'),
    ).toBeInTheDocument()
    expect(
      screen.queryByText('The C Programming Language (2nd Edition)'),
    ).not.toBeInTheDocument()
    expect(screen.getByLabelText('Category')).toHaveValue('electronics')
    expect(screen.getByLabelText('Status')).toHaveValue('AVAILABLE')
    expect(screen.getByLabelText('Sort by')).toHaveValue('price_asc')
    expect(router.state.location.search).toBe(
      '?category=electronics&status=AVAILABLE&sort=price_asc',
    )
  })
})
