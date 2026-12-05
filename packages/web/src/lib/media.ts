export async function uploadImage(file: File): Promise<{ id: number; url: string }> {
  const form = new FormData()
  form.append('file', file)
  const response = await fetch('/api/media', { method: 'POST', credentials: 'include', body: form })
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new Error(data?.error?.message ?? 'Could not upload this image.')
  return data
}
