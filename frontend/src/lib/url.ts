const rawBase = (import.meta.env.BASE_URL as string | undefined) ?? '/'

export const APP_BASE_PATH = rawBase.replace(/\/$/, '')
export const APP_HOME_URL = rawBase || '/'

export function assetUrl(path: string): string {
  if (!path) return path
  if (
    /^(?:[a-z][a-z0-9+.-]*:)?\/\//i.test(path) ||
    path.startsWith('data:') ||
    path.startsWith('blob:')
  ) {
    return path
  }
  if (!APP_BASE_PATH) return path
  return path.startsWith('/') ? `${APP_BASE_PATH}${path}` : `${APP_BASE_PATH}/${path}`
}
