import { useState, type ChangeEvent, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ListingFallback, SelectField } from '@/components/marketplace/MarketplaceShared'
import {
  Alert,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  FormField,
  Input,
  Spinner,
  Textarea,
} from '@/components/ui'
import { errorMessage, marketplaceClient, useListing } from '@/lib/marketplace'
import {
  CATEGORY_OPTIONS,
  CONDITION_OPTIONS,
  CURRENCY_OPTIONS,
  parsePriceToCents,
  type Listing,
  type ListingCategory,
  type ListingCondition,
  type ListingCurrency,
} from '@/types/marketplace'

const MAX_IMAGES = 4
const ALLOWED_MIME = new Set(['image/jpeg', 'image/png', 'image/webp'])

type FormState = {
  title: string
  description: string
  price: string
  currency: ListingCurrency
  category: ListingCategory
  condition: ListingCondition
  location: string
}
type FormErrors = Partial<Record<'title' | 'description' | 'price' | 'images', string>>

export default function ListingEditorPage() {
  const { id } = useParams()
  const numericId = id ? Number(id) : null
  const { listing, loading, error: loadError } = useListing(numericId)

  if (loading || loadError) {
    return <ListingFallback loading={loading} error={loadError} maxWidth="max-w-2xl" />
  }
  if (numericId !== null && (!listing || !listing.isMine)) {
    return (
      <ListingFallback
        loading={false}
        error={listing ? 'Only the seller can edit this listing.' : 'Listing not found.'}
        maxWidth="max-w-2xl"
      />
    )
  }
  return <ListingEditorForm key={listing?.id ?? 'new'} initial={listing} />
}

function ListingEditorForm({ initial }: { initial: Listing | null }) {
  const isEdit = initial !== null
  const navigate = useNavigate()

  const [form, setForm] = useState<FormState>({
    title: initial?.title ?? '',
    description: initial?.description ?? '',
    price: initial ? (initial.priceCents / 100).toFixed(2) : '',
    currency: initial?.currency ?? 'EUR',
    category: initial?.category ?? 'electronics',
    condition: initial?.condition ?? 'good',
    location: initial?.location ?? '',
  })
  const [images, setImages] = useState<Array<{ id: number; url: string }>>(
    initial ? initial.media.map(({ id, url }) => ({ id, url })) : [],
  )
  const [uploading, setUploading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [errors, setErrors] = useState<FormErrors>({})
  const [submitError, setSubmitError] = useState('')

  function setField<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((prev) => ({ ...prev, [key]: value }))
    if (key in errors) setErrors((prev) => ({ ...prev, [key]: undefined }))
  }

  async function handleFileSelect(event: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(event.target.files ?? [])
    event.target.value = ''
    if (!selected.length) return
    setErrors((prev) => ({ ...prev, images: undefined }))

    if (images.length + selected.length > MAX_IMAGES) {
      return setErrors((prev) => ({ ...prev, images: `You can attach up to ${MAX_IMAGES} images per listing.` }))
    }
    if (selected.some((f) => f.type && !ALLOWED_MIME.has(f.type))) {
      return setErrors((prev) => ({ ...prev, images: 'Use JPEG, PNG or WebP images.' }))
    }

    setUploading(true)
    try {
      const uploaded: Array<{ id: number; url: string }> = []
      for (const file of selected) uploaded.push(await marketplaceClient.uploadImage(file))
      setImages((cur) => [...cur, ...uploaded])
    } catch (err: unknown) {
      setErrors((prev) => ({ ...prev, images: err instanceof Error ? err.message : 'Could not upload image.' }))
    } finally {
      setUploading(false)
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting || uploading) return

    const nextErrors: FormErrors = {}
    const title = form.title.trim()
    const description = form.description.trim()
    const priceCents = parsePriceToCents(form.price)
    if (!title) nextErrors.title = 'Enter a title for your listing.'
    if (!description) nextErrors.description = 'Add a short description of the item.'
    if (priceCents === null) nextErrors.price = 'Enter a valid non-negative price (e.g. 0, 15, or 24.50).'

    setErrors(nextErrors)
    if (priceCents === null || Object.keys(nextErrors).length > 0) return

    setSubmitting(true)
    setSubmitError('')
    try {
      const payload = {
        title,
        description,
        priceCents,
        currency: form.currency,
        category: form.category,
        condition: form.condition,
        location: form.location.trim() || null,
        mediaIds: images.map((img) => img.id),
      }
      const saved = isEdit
        ? await marketplaceClient.update(initial.id, payload)
        : await marketplaceClient.create(payload)
      navigate(`/marketplace/${saved.id}`, { replace: true })
    } catch (err: unknown) {
      setSubmitError(errorMessage(err, 'Could not save the listing. Please try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  const backTo = isEdit ? `/marketplace/${initial.id}` : '/marketplace'

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <Link to={backTo} className="inline-block text-sm font-medium text-ink-muted hover:text-ink">
        ← {isEdit ? 'Back to listing' : 'Back to Marketplace'}
      </Link>

      <Card>
        <CardHeader>
          <CardTitle>{isEdit ? 'Edit listing' : 'Create a listing'}</CardTitle>
          <CardDescription>
            {isEdit
              ? 'Update details, price or photos for your item.'
              : 'Share an item with the community. Payments and pickup are arranged directly with the buyer.'}
          </CardDescription>
        </CardHeader>

        <CardContent>
          <form onSubmit={handleSubmit} noValidate className="space-y-5">
            {submitError ? <Alert tone="danger">{submitError}</Alert> : null}

            <Input
              label="Title"
              required
              maxLength={120}
              placeholder="e.g. Mechanical keyboard, Calculus textbook"
              value={form.title}
              error={errors.title}
              onChange={(e) => setField('title', e.target.value)}
            />

            <Textarea
              label="Description"
              required
              rows={5}
              maxLength={2000}
              placeholder="Describe the item's condition, included accessories, and pickup details..."
              value={form.description}
              error={errors.description}
              onChange={(e) => setField('description', e.target.value)}
            />

            <div className="grid gap-4 sm:grid-cols-2">
              <Input
                label="Price"
                required
                inputMode="decimal"
                placeholder="0.00"
                hint="Enter 0 for a free item."
                value={form.price}
                error={errors.price}
                onChange={(e) => setField('price', e.target.value)}
              />
              <SelectField
                label="Currency"
                required
                value={form.currency}
                options={CURRENCY_OPTIONS}
                onChange={(v) => setField('currency', v as ListingCurrency)}
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <SelectField
                label="Category"
                required
                value={form.category}
                options={CATEGORY_OPTIONS}
                onChange={(v) => setField('category', v as ListingCategory)}
              />
              <SelectField
                label="Condition"
                required
                value={form.condition}
                options={CONDITION_OPTIONS}
                onChange={(v) => setField('condition', v as ListingCondition)}
              />
            </div>

            <Input
              label="Pickup location (optional)"
              maxLength={120}
              placeholder="e.g. Heilbronn Campus"
              value={form.location}
              onChange={(e) => setField('location', e.target.value)}
            />

            <FormField
              label={`Photos (${images.length}/${MAX_IMAGES})`}
              hint="JPEG, PNG or WebP. The first image is used as the cover."
              error={errors.images}
            >
              {(control) => (
                <div className="space-y-3">
                  <input
                    {...control}
                    type="file"
                    multiple
                    accept="image/jpeg,image/png,image/webp"
                    disabled={uploading || submitting || images.length >= MAX_IMAGES}
                    onChange={(e) => void handleFileSelect(e)}
                    className="block w-full text-sm text-ink file:mr-3 file:rounded-full file:border-0 file:bg-surface-muted file:px-4 file:py-2 file:text-sm file:font-semibold file:text-ink hover:file:bg-line"
                  />

                  {uploading ? (
                    <div className="flex items-center gap-2 text-sm text-ink-muted">
                      <Spinner size="sm" label="Uploading image" />
                      <span>Uploading image…</span>
                    </div>
                  ) : null}

                  {images.length > 0 ? (
                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                      {images.map((img, i) => (
                        <div key={img.id} className="overflow-hidden rounded border border-line bg-surface-muted">
                          <img src={img.url} alt={`Listing photo ${i + 1}`} className="aspect-square w-full object-cover" />
                          <div className="flex justify-end p-1.5">
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => setImages((cur) => cur.filter((x) => x.id !== img.id))}
                              className="rounded px-1.5 py-0.5 text-xs font-medium text-danger hover:bg-danger/10"
                            >
                              Remove
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              )}
            </FormField>

            <div className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-4">
              <Button type="button" variant="secondary" disabled={submitting} onClick={() => navigate(backTo)}>
                Cancel
              </Button>
              <Button type="submit" loading={submitting} disabled={uploading}>
                {isEdit ? 'Save changes' : 'Publish listing'}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
