export type UploadedImage = { id: number; url: string }

export async function uploadImage(
  file: File,
  onProgress?: (percent: number) => void,
): Promise<UploadedImage> {
  const form = new FormData()
  form.append('file', file)

  if (!onProgress) {
    const response = await fetch('/api/media', { method: 'POST', credentials: 'include', body: form })
    const data = await response.json().catch(() => null)
    if (!response.ok || !data?.id || !data.url) {
      throw new Error(data?.error?.message ?? 'Could not upload this image.')
    }
    return data as UploadedImage
  }

  return await new Promise<UploadedImage>((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', '/api/media')
    request.withCredentials = true
    request.upload.addEventListener('progress', (event) => {
      if (!event.lengthComputable) return
      onProgress(Math.round((event.loaded / event.total) * 100))
    })
    request.addEventListener('load', () => {
      const data = (() => {
        try {
          return JSON.parse(request.responseText) as { id?: number; url?: string; error?: { message?: string } }
        } catch {
          return null
        }
      })()
      if (request.status >= 200 && request.status < 300 && data?.id && data.url) {
        onProgress(100)
        resolve({ id: data.id, url: data.url })
        return
      }
      reject(new Error(data?.error?.message ?? 'Could not upload this image.'))
    })
    request.addEventListener('error', () => reject(new Error('Could not upload this image.')))
    request.addEventListener('abort', () => reject(new Error('Upload was cancelled.')))
    request.send(form)
  })
}
