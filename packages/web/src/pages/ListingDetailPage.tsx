import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ListingBadges, ListingFallback } from '@/components/marketplace/MarketplaceShared'
import { Alert, Avatar, Button, Card, CardContent, CardHeader, CardTitle, Modal } from '@/components/ui'
import { api } from '@/lib/api'
import { useMocks } from '@/lib/auth'
import { errorMessage, marketplaceClient, useListing } from '@/lib/marketplace'
import { useAuthStore } from '@/stores/auth'
import { STATUS_OPTIONS, formatListingPrice } from '@/types/marketplace'

export default function ListingDetailPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const role = useAuthStore((state) => state.user?.role)
  const { listing, setListing, loading, error: loadError } = useListing(Number(id))

  const [selectedIdx, setSelectedIdx] = useState(0)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const [deleteOpen, setDeleteOpen] = useState(false)

  useEffect(() => setSelectedIdx(0), [listing?.id])

  async function runAction(fn: () => Promise<void>, fallback: string, onFail?: () => void) {
    setBusy(true)
    setActionError('')
    try {
      await fn()
    } catch (err: unknown) {
      setActionError(errorMessage(err, fallback))
      onFail?.()
    } finally {
      setBusy(false)
    }
  }

  if (loading || loadError || !listing) return <ListingFallback loading={loading} error={loadError} />

  const canModerate = role === 'MODERATOR' || role === 'ADMIN'
  const activeImage = listing.media[selectedIdx]
  const sellerProfile = `/profile/${encodeURIComponent(listing.sellerUsername)}`

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link to="/marketplace" className="text-sm font-medium text-ink-muted hover:text-ink">
          ← Back to Marketplace
        </Link>

        {listing.isMine ? (
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to={`/marketplace/${listing.id}/edit`}
              className="inline-flex h-9 items-center justify-center rounded-full border border-line bg-surface px-4 text-sm font-semibold text-ink hover:bg-surface-muted"
            >
              Edit listing
            </Link>
            <Button type="button" variant="danger" size="sm" onClick={() => setDeleteOpen(true)}>
              Delete
            </Button>
          </div>
        ) : canModerate ? (
          <Button type="button" variant="danger" size="sm" onClick={() => setDeleteOpen(true)}>
            Remove listing (Mod)
          </Button>
        ) : null}
      </div>

      {actionError ? <Alert tone="danger">{actionError}</Alert> : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <div className="space-y-5">
          <Card className="overflow-hidden">
            <div className="aspect-[4/3] w-full bg-surface-muted">
              {activeImage ? (
                <img src={activeImage.url} alt={listing.title} className="h-full w-full object-contain" />
              ) : (
                <div className="flex h-full w-full items-center justify-center text-sm font-medium text-ink-muted">
                  No photos uploaded for this listing
                </div>
              )}
            </div>

            {listing.media.length > 1 ? (
              <div className="flex gap-2 overflow-x-auto border-t border-line p-3">
                {listing.media.map((img, i) => (
                  <button
                    key={img.id}
                    type="button"
                    aria-label={`View photo ${i + 1}`}
                    onClick={() => setSelectedIdx(i)}
                    className={`h-16 w-16 shrink-0 overflow-hidden rounded border-2 ${
                      i === selectedIdx ? 'border-brand' : 'border-transparent opacity-75 hover:opacity-100'
                    }`}
                  >
                    <img src={img.url} alt="" className="h-full w-full object-cover" />
                  </button>
                ))}
              </div>
            ) : null}
          </Card>

          <Card>
            <CardHeader><CardTitle>Description</CardTitle></CardHeader>
            <CardContent>
              <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-ink">
                {listing.description}
              </p>
            </CardContent>
          </Card>
        </div>

        <div className="space-y-5">
          <Card className="space-y-4 p-5">
            <ListingBadges listing={listing} />
            <div>
              <h1 className="font-display text-2xl font-bold text-ink">{listing.title}</h1>
              <p className="mt-2 font-display text-3xl font-bold text-brand">
                {formatListingPrice(listing.priceCents, listing.currency)}
              </p>
            </div>

            <dl className="space-y-2 border-t border-line pt-4 text-sm">
              {listing.location ? (
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-muted">Pickup location</dt>
                  <dd className="font-medium text-ink">{listing.location}</dd>
                </div>
              ) : null}
              <div className="flex justify-between gap-2">
                <dt className="text-ink-muted">Posted</dt>
                <dd className="font-medium text-ink">{new Date(listing.createdAt).toLocaleDateString()}</dd>
              </div>
            </dl>

            {listing.isMine ? (
              <div className="space-y-2 border-t border-line pt-4">
                <p className="text-sm font-medium text-ink">Availability status</p>
                <div className="flex flex-wrap gap-2">
                  {STATUS_OPTIONS.map((opt) => (
                    <Button
                      key={opt.value}
                      type="button"
                      size="sm"
                      variant={listing.status === opt.value ? 'primary' : 'secondary'}
                      disabled={busy || listing.status === opt.value}
                      onClick={() =>
                        void runAction(
                          async () => setListing(await marketplaceClient.updateStatus(listing.id, opt.value)),
                          'Could not update listing status.',
                        )
                      }
                    >
                      {opt.label}
                    </Button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="border-t border-line pt-4">
                <Button
                  type="button"
                  fullWidth
                  loading={busy}
                  disabled={listing.status === 'SOLD'}
                  onClick={() => {
                    if (useMocks) return navigate('/messages')
                    void runAction(async () => {
                      const { id: convId } = await api.post<{ id: number }>('/conversations', {
                        user_id: listing.sellerId,
                      })
                      navigate(`/messages/${convId}`)
                    }, 'Could not start a conversation with the seller.')
                  }}
                >
                  {listing.status === 'SOLD' ? 'Item sold' : 'Message seller'}
                </Button>
              </div>
            )}
          </Card>

          <Card className="p-5">
            <p className="text-xs font-semibold uppercase tracking-wider text-ink-muted">Seller</p>
            <div className="mt-3 flex items-center justify-between gap-3">
              <Link to={sellerProfile} className="flex items-center gap-3 hover:opacity-85">
                <Avatar name={listing.sellerUsername} src={listing.sellerAvatarUrl ?? undefined} size="md" />
                <div>
                  <p className="font-semibold text-ink">{listing.sellerUsername}</p>
                  <p className="text-xs text-ink-muted">{listing.sellerPublicId}</p>
                </div>
              </Link>
              <Link to={sellerProfile} className="text-sm font-medium text-brand hover:underline">
                View profile
              </Link>
            </div>
          </Card>
        </div>
      </div>

      <Modal
        open={deleteOpen}
        title="Delete listing?"
        description="This permanently removes the listing and unlinks its photos."
        onClose={() => !busy && setDeleteOpen(false)}
        footer={
          <>
            <Button type="button" variant="secondary" disabled={busy} onClick={() => setDeleteOpen(false)}>
              Cancel
            </Button>
            <Button
              type="button"
              variant="danger"
              loading={busy}
              onClick={() =>
                void runAction(
                  async () => {
                    await marketplaceClient.remove(listing.id)
                    navigate('/marketplace', { replace: true })
                  },
                  'Could not delete this listing.',
                  () => setDeleteOpen(false),
                )
              }
            >
              Delete listing
            </Button>
          </>
        }
      >
        <p className="text-sm text-ink-muted">
          Are you sure you want to delete <strong className="text-ink">{listing.title}</strong>? This
          action cannot be undone.
        </p>
      </Modal>
    </div>
  )
}
